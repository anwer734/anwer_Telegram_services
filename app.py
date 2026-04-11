import os
import json
import time
import logging
import asyncio
import threading
import re
import uuid
from threading import Lock
from datetime import datetime
from functools import wraps
from flask import Flask, session, request, jsonify, render_template, send_from_directory
from flask_socketio import SocketIO, emit, join_room, leave_room
from telethon import events

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.secret_key = os.environ.get("SESSION_SECRET", "telegram_secret_2024")
app.config['PERMANENT_SESSION_LIFETIME'] = 3600 * 24 * 30
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024

ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "772997043anwer"

socketio = SocketIO(
    app,
    cors_allowed_origins="*",
    async_mode='threading',
    ping_timeout=60,
    ping_interval=25,
    logger=False,
    engineio_logger=False,
    allow_upgrades=False,
    transports=['polling']
)

SESSIONS_DIR = "sessions"
UPLOADS_DIR = "static/uploads"
os.makedirs(SESSIONS_DIR, exist_ok=True)
os.makedirs(UPLOADS_DIR, exist_ok=True)

API_ID = 22043994
API_HASH = '56f64582b363d367280db96586b97801'
DATA_FILE = "academic_knowledge.json"

# ========== دوال استخراج الروابط والكلمات (محسنة) ==========
def parse_entities(raw_text):
    entities = []
    found_raw = set()
    def add(val):
        k = val.lower().lstrip('@')
        if k not in found_raw and len(k) >= 4:
            found_raw.add(k)
            entities.append(val)
    patterns = [
        r'https?://t\.me/\+([A-Za-z0-9_-]+)',
        r'https?://t\.me/joinchat/([A-Za-z0-9_-]+)',
        r'https?://t\.me/([A-Za-z][A-Za-z0-9_]{3,})',
        r'(?<![/\w@])t\.me/\+?([A-Za-z0-9_-]{4,})',
        r'@([A-Za-z0-9_]{5,})',
        r'(?<!\d)(-100\d{9,})(?!\d)'
    ]
    for pattern in patterns:
        for m in re.findall(pattern, raw_text):
            add(m)
    if not entities:
        parts = set(re.split(r'[\n,،\s|؛;/\\]+', raw_text))
        for p in parts:
            p = p.strip().lstrip('@')
            if p and len(p) >= 5 and not re.search(r'[أ-ي]', p) and re.match(r'^[A-Za-z0-9_+-]+$', p):
                add(p)
    return entities

def parse_keywords(raw_text):
    seen = set()
    kws = []
    for kw in re.split(r'[\n,،|؛;]+', raw_text):
        kw = kw.strip()
        if kw and kw.lower() not in seen:
            seen.add(kw.lower())
            kws.append(kw)
    return kws

PREDEFINED_USERS = {
    "user_1": {"id": "user_1", "name": "المستخدم الأول", "icon": "fas fa-user", "color": "#5865f2"},
    "user_2": {"id": "user_2", "name": "المستخدم الثاني", "icon": "fas fa-user-tie", "color": "#3ba55c"},
    "user_3": {"id": "user_3", "name": "المستخدم الثالث", "icon": "fas fa-user-graduate", "color": "#faa81a"},
    "user_4": {"id": "user_4", "name": "المستخدم الرابع", "icon": "fas fa-user-cog", "color": "#ed4245"},
    "user_5": {"id": "user_5", "name": "المستخدم الخامس", "icon": "fas fa-user-astronaut", "color": "#6f42c1"},
}

USERS = {}
USERS_LOCK = Lock()

def save_settings(user_id, settings):
    try:
        path = os.path.join(SESSIONS_DIR, f"{user_id}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        logger.error(f"Save settings error: {e}")
        return False

def load_settings(user_id):
    try:
        path = os.path.join(SESSIONS_DIR, f"{user_id}.json")
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as e:
        logger.error(f"Load settings error: {e}")
    return {}

# ========== البوت التعليمي (لهجة غير رسمية) ==========
class LearningBot:
    def __init__(self, user_id=None):
        self.user_id = user_id
        self.client = None
        self.is_monitoring = False
        self.reply_in_groups = False
        self.knowledge = self.load_knowledge()
        self.unknown_requests = []
        self.conversations = {}

    def load_knowledge(self):
        if os.path.exists(DATA_FILE):
            try:
                with open(DATA_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except:
                pass
        return {
            "حل واجب": {
                "description": "حل الواجبات والمسائل الدراسية",
                "questions": ["وش المادة؟", "كم سؤال؟", "متى تحتاجه؟"],
                "intent_keywords": ["حل", "واجب", "مسألة", "سؤال", "تمارين"]
            },
            "بحث": {
                "description": "إعداد البحوث الأكاديمية",
                "questions": ["وش موضوع البحث؟", "كم صفحة؟", "تريد مراجع؟"],
                "intent_keywords": ["بحث", "تقرير", "مشروع", "دراسة"]
            },
            "تلخيص": {
                "description": "تلخيص الكتب والمحاضرات",
                "questions": ["وش المحتوى؟", "كم صفحة؟", "ملخص مفصل ولا مختصر؟"],
                "intent_keywords": ["تلخيص", "ملخص", "اختصار"]
            },
            "ترجمة": {
                "description": "ترجمة النصوص",
                "questions": ["اللغة المصدر؟", "كم كلمة؟", "أكاديمية ولا عادية؟"],
                "intent_keywords": ["ترجمة", "ترجم", "نقل"]
            }
        }

    def save_knowledge(self):
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(self.knowledge, f, ensure_ascii=False, indent=4)

    async def start_with_client(self, client):
        self.client = client
        self.register_handlers()
        logger.info(f"✅ البوت التعليمي بدأ للمستخدم {self.user_id}")

    def register_handlers(self):
        @self.client.on(events.NewMessage)
        async def handler(event):
            if not self.is_monitoring:
                return
            await self.handle_message(event)

    def detect_service(self, text):
        text_low = text.lower()
        best_match = None
        best_score = 0
        for service, data in self.knowledge.items():
            for kw in data.get("intent_keywords", []):
                if kw in text_low:
                    score = len(kw)
                    if score > best_score:
                        best_score = score
                        best_match = service
        return best_match

    async def handle_message(self, event):
        try:
            text = event.message.text
            if not text or len(text) < 5:
                return

            sender = await event.get_sender()
            sender_id = sender.id
            sender_name = getattr(sender, 'first_name', '') or getattr(sender, 'username', '') or 'عزيزي'
            is_group = event.is_group
            chat_id = event.chat_id

            if is_group:
                conv_key = f"group_{chat_id}_{sender_id}"
            else:
                conv_key = f"private_{sender_id}"

            if conv_key in self.conversations:
                await self.handle_active_conversation(event, sender, conv_key, text, sender_name)
                return

            if is_group and not self.reply_in_groups:
                return

            service = self.detect_service(text)
            if service:
                await self.start_service_conversation(event, sender, conv_key, service, sender_name)
            else:
                if any(kw in text.lower() for kw in ["محتاج", "ابي", "اريد", "مساعدة", "يساعد"]):
                    self.unknown_requests.append({
                        "raw_text": text,
                        "suggested_name": text[:50],
                        "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
                        "chat_id": chat_id,
                        "sender_name": sender_name
                    })
                    socketio.emit('new_unknown', self.unknown_requests[-1], to=self.user_id)

        except Exception as e:
            logger.error(f"خطأ في البوت: {e}")

    async def start_service_conversation(self, event, sender, conv_key, service, sender_name):
        intro_msg = self.get_intro_message(service, sender_name)
        await event.reply(intro_msg)

        data = self.knowledge[service]
        self.conversations[conv_key] = {
            "service": service,
            "step": -1,
            "details": {},
            "questions": data["questions"],
            "sender_name": sender_name,
            "service_type": None
        }
        socketio.emit('log_update', {"message": f"🤖 بدأ محادثة {service} مع {sender_name}"}, to=self.user_id)

    def get_intro_message(self, service, sender_name):
        if service == "حل واجب":
            return f"ابشر وش عندك اخوي بساعدك فية. واجب ولا اختبار؟"
        elif service == "بحث":
            return f"هلا اخوي وش بحثك ابشر بسوية لك"
        elif service == "تلخيص":
            return f"اهلا وش المحتوى اللي تبي تلخيصه؟"
        elif service == "ترجمة":
            return f"مرحبًا وش النص اللي تبي ترجمته؟"
        else:
            return f"ابشر وش تحتاج؟ خبرني التفاصيل"

    async def handle_active_conversation(self, event, sender, conv_key, text, sender_name):
        conv = self.conversations[conv_key]
        step = conv["step"]
        service = conv["service"]
        questions = conv["questions"]

        if step == -1:
            text_low = text.lower()
            if "واجب" in text_low:
                service_type = "واجب"
                await event.reply("ابشر ارسل واجبك وابشر ما يهمك")
            elif "اختبار" in text_low or "كويز" in text_low:
                service_type = "اختبار"
                await event.reply("متى اختبارك؟")
            elif "بحث" in text_low or "مشروع" in text_low:
                service_type = "بحث"
                await event.reply("ابشر وش بحثك؟ ارسل العنوان والتفاصيل")
            elif "تلخيص" in text_low:
                service_type = "تلخيص"
                await event.reply("ارسل النص اللي تبي تلخيصه")
            else:
                service_type = "خدمة"
                await event.reply("شنو التفاصيل بالضبط؟")
            conv["service_type"] = service_type
            conv["step"] = 0
            return

        if step < len(questions):
            conv["details"][f"q{step+1}"] = text
            conv["step"] = step + 1
            if step + 1 < len(questions):
                next_q = questions[step + 1]
                await event.reply(next_q)
            else:
                details_text = "\n".join([f"- {q}: {a}" for q, a in zip(questions, conv["details"].values())])
                final_msg = (
                    f"ممتاز {sender_name} ✅\n\n"
                    f"تم استلام طلبك بخصوص {conv['service_type']}.\n"
                    f"التفاصيل:\n{details_text}\n\n"
                    f"راح أتواصل معاك قريباً عشان نكمل. إذا عندك إضافة خبرني 😊"
                )
                await event.reply(final_msg)
                del self.conversations[conv_key]
                socketio.emit('log_update', {"message": f"🤖 اكتمل طلب {service} من {sender_name}"}, to=self.user_id)

    async def handle_alert(self, alert, sender_id, sender_name, chat_title, keyword):
        if not self.is_monitoring:
            return
        try:
            service = self.detect_service(keyword)
            msg = f"ابشر وش تحتاج؟ {keyword} عندي خدمة تساعدك"
            await self.client.send_message(sender_id, msg)
            socketio.emit('log_update', {"message": f"🤖 تم التواصل مع {sender_name} بخصوص {keyword}"}, to=self.user_id)
        except Exception as e:
            logger.error(f"خطأ في معالجة التنبيه: {e}")

    def get_unknown_requests(self):
        return self.unknown_requests

    def clear_unknown(self):
        self.unknown_requests = []

    def add_service(self, name, desc, questions=None, keywords=None):
        if name and desc:
            self.knowledge[name] = {
                "description": desc,
                "questions": questions or ["شنو التفاصيل؟", "متى تحتاجه؟"],
                "intent_keywords": keywords or [name]
            }
            self.save_knowledge()
            return True
        return False

    def delete_service(self, name):
        if name in self.knowledge:
            del self.knowledge[name]
            self.save_knowledge()
            return True
        return False

    def get_services(self):
        return self.knowledge

    def toggle_reply_in_groups(self):
        self.reply_in_groups = not self.reply_in_groups
        return self.reply_in_groups


learning_bots = {}
LEARNING_LOCK = Lock()

def get_learning_bot(user_id):
    with LEARNING_LOCK:
        if user_id not in learning_bots:
            learning_bots[user_id] = LearningBot(user_id)
        return learning_bots[user_id]


# ========== دوال المستخدم وإدارة الجلسات ==========
class UserData:
    def __init__(self, user_id):
        self.user_id = user_id
        self.client_manager = None
        self.settings = {}
        self.stats = {"sent": 0, "errors": 0, "alerts": 0, "replies": 0}
        self.connected = False
        self.authenticated = False
        self.awaiting_code = False
        self.awaiting_password = False
        self.phone_code_hash = None
        self.monitoring_active = False
        self.is_running = False
        self.thread = None
        self.phone_number = None
        self.auto_replies = []
        self.telegram_name = None
        self.sent_batches = []
        self.pending_auto_code = None
        self.last_seen = None
        self.blocked = False
        self.disabled = False
        self.alerts = []
        self.scheduled_active = False
        self.scheduled_interval = 0
        self.scheduled_groups = []
        self.scheduled_message = ""
        self.scheduled_image = None
        self.repeat_sending_active = False
        self.current_repeat_interval = 0

    def to_dict(self):
        slot = self.user_id.split('__', 1)[1] if '__' in self.user_id else self.user_id
        return {
            "user_id": self.user_id,
            "name": PREDEFINED_USERS.get(slot, {}).get("name", slot),
            "phone": self.phone_number,
            "authenticated": self.authenticated,
            "last_seen": self.last_seen.isoformat() if self.last_seen else None,
            "blocked": self.blocked,
            "disabled": self.disabled,
            "groups": self.settings.get("groups", []),
            "watch_words": self.settings.get("watch_words", []),
            "auto_replies": self.auto_replies,
            "alerts_count": len(self.alerts),
            "monitoring_active": self.monitoring_active,
            "scheduled_active": self.scheduled_active,
        }


class TelegramClientManager:
    def __init__(self, user_id):
        self.user_id = user_id
        self.client = None
        self.loop = None
        self.thread = None
        self.stop_flag = threading.Event()
        self.is_ready = threading.Event()
        self.event_handlers_registered = False
        self.scheduled_thread = None
        self.scheduled_stop = threading.Event()
        self.keep_alive = True
        self.learning_bot = None

    # ========== دوال الإرسال المتكرر المحسنة ==========
    def start_repeat_sending(self, groups, message, image_path, interval_minutes):
        """بدء الإرسال المتكرر مع إيقاف أي جلسة سابقة"""
        self.stop_repeat_sending()
        
        with USERS_LOCK:
            ud = USERS.get(self.user_id)
            if ud:
                ud.repeat_sending_active = True
                ud.current_repeat_interval = interval_minutes
                ud.scheduled_active = True
                ud.scheduled_interval = interval_minutes
                ud.scheduled_groups = groups
                ud.scheduled_message = message
                ud.scheduled_image = image_path
                settings = load_settings(self.user_id)
                settings['scheduled_active'] = True
                settings['scheduled_interval'] = interval_minutes
                settings['scheduled_groups'] = groups
                settings['scheduled_message'] = message
                settings['scheduled_image'] = image_path
                save_settings(self.user_id, settings)
        
        self.scheduled_stop.clear()
        self.scheduled_thread = threading.Thread(
            target=self._scheduled_worker,
            args=(groups, message, image_path, interval_minutes),
            daemon=True
        )
        self.scheduled_thread.start()

    def stop_repeat_sending(self):
        """إيقاف الإرسال المتكرر مع تنظيف الخيط"""
        with USERS_LOCK:
            ud = USERS.get(self.user_id)
            if ud:
                ud.repeat_sending_active = False
                ud.scheduled_active = False
                settings = load_settings(self.user_id)
                settings['scheduled_active'] = False
                save_settings(self.user_id, settings)
        
        self.scheduled_stop.set()
        if self.scheduled_thread and self.scheduled_thread.is_alive():
            self.scheduled_thread.join(timeout=2)

    def get_repeat_status(self):
        with USERS_LOCK:
            ud = USERS.get(self.user_id)
            if ud:
                return {
                    "active": ud.repeat_sending_active,
                    "interval": ud.current_repeat_interval,
                    "groups_count": len(ud.scheduled_groups) if ud.scheduled_groups else 0
                }
        return {"active": False, "interval": 0, "groups_count": 0}

    def _scheduled_worker(self, groups, message, image_path, interval_minutes):
        """خادم الإرسال المتكرر المحسن"""
        socketio.emit('log_update', {"message": f"📅 بدأ الإرسال المتكرر كل {interval_minutes} دقيقة"}, to=self.user_id)
        iteration = 0
        while not self.scheduled_stop.is_set():
            iteration += 1
            try:
                socketio.emit('log_update', {"message": f"🔄 جولة الإرسال #{iteration}"}, to=self.user_id)
                self.run_coroutine(self._send_to_groups(groups, message, image_path), timeout=120)
            except Exception as e:
                error_msg = f"⚠️ خطأ في الإرسال المتكرر: {str(e)[:150]}"
                logger.error(f"Repeat send error: {e}")
                socketio.emit('log_update', {"message": error_msg}, to=self.user_id)
            
            remaining_seconds = interval_minutes * 60
            while remaining_seconds > 0 and not self.scheduled_stop.is_set():
                sleep_chunk = min(5, remaining_seconds)
                time.sleep(sleep_chunk)
                remaining_seconds -= sleep_chunk
        
        socketio.emit('log_update', {"message": "⏹ تم إيقاف الإرسال المتكرر"}, to=self.user_id)

    # ========== دوال العميل الأساسية ==========
    def start_client_thread(self):
        if self.thread and self.thread.is_alive():
            if self.is_ready.is_set() and self.client and self.client.is_connected():
                return True
            else:
                logger.warning(f"Client thread for {self.user_id} is alive but not ready, stopping it")
                self.stop()
                self.thread.join(timeout=3)
                self.thread = None

        self.stop_flag.clear()
        self.is_ready.clear()
        self.keep_alive = True
        self.thread = threading.Thread(target=self._run_client_loop, daemon=True)
        self.thread.start()
        ready = self.is_ready.wait(timeout=30)
        if not ready:
            logger.error(f"Client thread for {self.user_id} did not become ready within 30 seconds")
        return ready

    def _run_client_loop(self):
        try:
            from telethon import TelegramClient
            self.loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self.loop)

            session_file = os.path.join(SESSIONS_DIR, f"{self.user_id}_session")
            if API_ID and API_HASH:
                self.client = TelegramClient(session_file, int(API_ID), API_HASH, loop=self.loop)
            else:
                logger.error("API_ID or API_HASH not set")
                self.is_ready.set()
                return

            self.loop.run_until_complete(self._client_main())
        except Exception as e:
            logger.error(f"Client thread error for {self.user_id}: {e}")
            self.is_ready.set()
        finally:
            if self.loop and not self.loop.is_closed():
                self.loop.close()

    async def _client_main(self):
        try:
            await self.client.connect()
            self.is_ready.set()
            logger.info(f"Client for {self.user_id} connected")

            await self._register_event_handlers()

            if await self.client.is_user_authorized():
                with USERS_LOCK:
                    ud = USERS.get(self.user_id)
                    if ud:
                        ud.authenticated = True
                        ud.connected = True
                        if ud.settings.get('monitoring_active'):
                            ud.monitoring_active = True
                            ud.is_running = True
                        if ud.settings.get('scheduled_active'):
                            ud.scheduled_active = True
                            ud.scheduled_interval = ud.settings.get('scheduled_interval', 0)
                            ud.scheduled_groups = ud.settings.get('scheduled_groups', [])
                            ud.scheduled_message = ud.settings.get('scheduled_message', '')
                            ud.scheduled_image = ud.settings.get('scheduled_image')
                            if ud.scheduled_active and ud.scheduled_interval > 0 and ud.scheduled_groups:
                                self.start_scheduled(
                                    ud.scheduled_groups,
                                    ud.scheduled_message,
                                    ud.scheduled_image,
                                    ud.scheduled_interval
                                )
                try:
                    me = await self.client.get_me()
                    if me:
                        tg_name = (getattr(me, 'first_name', '') or '') + (' ' + (getattr(me, 'last_name', '') or '')).rstrip()
                        tg_name = tg_name.strip()
                        with USERS_LOCK:
                            ud2 = USERS.get(self.user_id)
                            if ud2 and tg_name:
                                ud2.telegram_name = tg_name
                        socketio.emit('telegram_name_update', {'name': tg_name}, to=self.user_id)
                except Exception as me_err:
                    logger.warning(f"Could not get 'me' for {self.user_id}: {me_err}")

                bot = get_learning_bot(self.user_id)
                if bot.is_monitoring:
                    await bot.start_with_client(self.client)
                    self.learning_bot = bot

                logger.info(f"✅ {self.user_id} auto-authorized")
            else:
                logger.info(f"Client for {self.user_id} not authorized yet")

            last_ping = time.time()
            while not self.stop_flag.is_set() and self.keep_alive:
                await asyncio.sleep(5)
                try:
                    if time.time() - last_ping > 30:
                        last_ping = time.time()
                        if self.client and self.client.is_connected():
                            await self.client.get_me()
                        else:
                            logger.warning(f"Client {self.user_id} disconnected, reconnecting...")
                            await self.client.connect()
                except Exception as e:
                    logger.error(f"Keep-alive error for {self.user_id}: {e}")
                    try:
                        await self.client.connect()
                    except:
                        pass

        except Exception as e:
            logger.error(f"Client main error for {self.user_id}: {e}")
        finally:
            if self.client:
                try:
                    await self.client.disconnect()
                except:
                    pass

    async def _handle_session_revoked(self):
        logger.info(f"🔴 Session revoked for {self.user_id}")
        with USERS_LOCK:
            ud = USERS.get(self.user_id)
            if ud:
                ud.authenticated = False
                ud.connected = False
                ud.awaiting_code = False
                ud.awaiting_password = False
                ud.monitoring_active = False
                ud.is_running = False
                ud.scheduled_active = False

        for suffix in ['_session', '_session.session']:
            path = os.path.join(SESSIONS_DIR, f"{self.user_id}{suffix}")
            if os.path.exists(path):
                try:
                    os.remove(path)
                except:
                    pass

        settings = load_settings(self.user_id)
        settings.pop('phone', None)
        save_settings(self.user_id, settings)

        socketio.emit('session_revoked', {
            "message": "⚠️ تم إلغاء الجلسة من تيليجرام - يرجى تسجيل الدخول مجدداً"
        }, to=self.user_id)
        socketio.emit('log_update', {
            "message": "🔴 الجلسة أُلغيت من تيليجرام - تم قطع الاتصال تلقائياً"
        }, to=self.user_id)
        self.stop_flag.set()

    async def _start_code_listener(self):
        try:
            from telethon import events as telethon_events
            from telethon.tl.types import UpdateServiceNotification

            code_found = asyncio.Event()
            CODE_PATTERN = re.compile(r'\b(\d{5,6})\b')

            def _emit_code(code):
                code_found.set()
                socketio.emit('auto_code', {'code': code}, to=self.user_id)
                socketio.emit('log_update', {
                    'message': f'📩 تم استلام كود التحقق ({code}) تلقائياً'
                }, to=self.user_id)

            @self.client.on(telethon_events.Raw(UpdateServiceNotification))
            async def service_notif_handler(update):
                if code_found.is_set():
                    return
                text = getattr(update, 'message', '') or ''
                match = CODE_PATTERN.search(text)
                if match:
                    _emit_code(match.group(1))

            @self.client.on(telethon_events.NewMessage(from_users=777000))
            async def telegram_svc_handler(event):
                if code_found.is_set():
                    return
                text = event.message.message or ''
                match = CODE_PATTERN.search(text)
                if match:
                    _emit_code(match.group(1))

            await asyncio.wait_for(code_found.wait(), timeout=120)

        except asyncio.TimeoutError:
            pass
        except Exception as e:
            logger.error(f"Code listener error for {self.user_id}: {e}")

    async def _register_event_handlers(self):
        if self.event_handlers_registered:
            return
        try:
            from telethon import events

            @self.client.on(events.NewMessage)
            async def handler(event):
                await self._handle_message(event)

            self.event_handlers_registered = True
            logger.info(f"✅ Event handlers registered for {self.user_id}")
        except Exception as e:
            logger.error(f"Register handlers error for {self.user_id}: {e}")

    # ========== دالة المراقبة المستقلة ==========
    async def monitor_message(self, event, chat, chat_title, chat_username, chat_id, msg_text, msg_lower, msg_time_str):
        """
        تراقب الرسائل الواردة وتتحقق من وجود كلمات مراقبة (watch_words)
        وعند العثور على كلمة مراقبة تصدر تنبيهات وترسل إشعارات.
        """
        try:
            with USERS_LOCK:
                ud = USERS.get(self.user_id)
                if not ud:
                    return
                monitoring = ud.monitoring_active
                current_settings = dict(ud.settings)

            if not monitoring:
                return

            watch_words = current_settings.get('watch_words', [])
            if not watch_words:
                fresh = load_settings(self.user_id)
                watch_words = fresh.get('watch_words', [])

            msg_normalized = ' '.join(msg_text.split()).lower()

            for kw in watch_words:
                kw_clean = ' '.join(kw.split()).lower() if kw else ''
                if kw_clean and (kw_clean in msg_normalized or kw_clean in msg_lower):
                    sender = await event.get_sender()
                    sender_id = getattr(sender, 'id', None)
                    sender_first = getattr(sender, 'first_name', '') or ''
                    sender_last = getattr(sender, 'last_name', '') or ''
                    sender_username = getattr(sender, 'username', None)
                    sender_name = (f"{sender_first} {sender_last}".strip()
                                   or sender_username or str(sender_id) or 'غير معروف')

                    if sender_username:
                        sender_link = f"https://t.me/{sender_username}"
                    elif sender_id:
                        sender_link = f"tg://user?id={sender_id}"
                    else:
                        sender_link = None

                    if chat_username:
                        group_link = f"https://t.me/{chat_username}"
                    elif chat_id:
                        group_link = f"https://t.me/c/{str(chat_id).lstrip('-100')}"
                    else:
                        group_link = None

                    alert = {
                        "keyword": kw,
                        "group": chat_title,
                        "group_link": group_link,
                        "group_username": chat_username,
                        "group_id": chat_id,
                        "message": msg_text[:500],
                        "full_message": msg_text,
                        "sender": sender_name,
                        "sender_id": sender_id,
                        "sender_username": sender_username,
                        "sender_link": sender_link,
                        "timestamp": datetime.now().strftime('%H:%M:%S'),
                        "message_time": msg_time_str,
                        "message_id": event.message.id
                    }

                    with USERS_LOCK:
                        ud2 = USERS.get(self.user_id)
                        if ud2:
                            ud2.stats['alerts'] = ud2.stats.get('alerts', 0) + 1
                            ud2.alerts.insert(0, alert)
                            if len(ud2.alerts) > 100:
                                ud2.alerts.pop()
                            socketio.emit('stats_update', dict(ud2.stats), to=self.user_id)

                    socketio.emit('new_alert', alert, to=self.user_id)
                    socketio.emit('log_update', {
                        "message": f"🚨 تنبيه: '{kw}' في [{chat_title}] من [{sender_name}]"
                    }, to=self.user_id)

                    if self.learning_bot and self.learning_bot.is_monitoring:
                        await self.learning_bot.handle_alert(alert, sender_id, sender_name, chat_title, kw)

                    try:
                        sender_ref = f"@{sender_username}" if sender_username else sender_name
                        group_ref = f"@{chat_username}" if chat_username else chat_title
                        notif = (f"🚨 تنبيه كلمة: {kw}\n"
                                 f"📍 المجموعة: {group_ref}\n"
                                 f"👤 المرسل: {sender_ref}\n"
                                 f"⏰ الوقت: {msg_time_str}\n"
                                 f"💬 الرسالة:\n{msg_text[:300]}")
                        await self.client.send_message('me', notif[:4000])
                    except:
                        pass

        except Exception as e:
            logger.error(f"خطأ في المراقبة: {e}")

    async def _handle_message(self, event):
        try:
            if not event.message.text:
                return

            chat = await event.get_chat()
            chat_title = getattr(chat, 'title', None) or getattr(chat, 'first_name', 'مستخدم')
            chat_username = getattr(chat, 'username', None)
            chat_id = getattr(chat, 'id', None)

            if chat_username:
                group_link = f"https://t.me/{chat_username}"
            elif chat_id:
                group_link = f"https://t.me/c/{str(chat_id).lstrip('-100')}"
            else:
                group_link = None

            with USERS_LOCK:
                ud = USERS.get(self.user_id)
                if not ud:
                    return
                monitoring = ud.monitoring_active
                auto_replies = list(ud.auto_replies or [])
                current_settings = dict(ud.settings)

            msg_text = event.message.text
            msg_lower = msg_text.lower()

            msg_date = event.message.date
            if msg_date:
                try:
                    msg_time_str = msg_date.astimezone().strftime('%Y-%m-%d %H:%M:%S')
                except:
                    msg_time_str = msg_date.strftime('%Y-%m-%d %H:%M:%S')
            else:
                msg_time_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

            # ========== المراقبة ==========
            if monitoring:
                await self.monitor_message(event, chat, chat_title, chat_username, chat_id,
                                           msg_text, msg_lower, msg_time_str)

            # ========== الرد التلقائي ==========
            fresh_rules = load_settings(self.user_id)
            live_auto_replies = fresh_rules.get('auto_replies', [])
            if not live_auto_replies:
                live_auto_replies = auto_replies

            for rule in live_auto_replies:
                kw = (rule.get('keyword', '') or '').strip()
                reply_text = (rule.get('reply', '') or '').strip()
                if not kw or not reply_text:
                    continue
                kw_clean = ' '.join(kw.split()).lower()
                msg_norm = ' '.join(msg_text.split()).lower()
                if kw_clean in msg_norm or kw_clean in msg_lower:
                    try:
                        MAX_TG = 4096
                        if len(reply_text) <= MAX_TG:
                            await event.message.reply(reply_text)
                        else:
                            await event.message.reply(reply_text[:MAX_TG])
                            for chunk_start in range(MAX_TG, len(reply_text), MAX_TG):
                                await asyncio.sleep(0.5)
                                await self.client.send_message(
                                    await event.get_chat(),
                                    reply_text[chunk_start:chunk_start + MAX_TG]
                                )

                        with USERS_LOCK:
                            ud2 = USERS.get(self.user_id)
                            if ud2:
                                ud2.stats['replies'] = ud2.stats.get('replies', 0) + 1
                                socketio.emit('stats_update', dict(ud2.stats), to=self.user_id)

                        socketio.emit('auto_reply_event', {
                            "chat": chat_title,
                            "original_msg": msg_text[:300],
                            "reply_msg": reply_text[:300],
                            "keyword": kw,
                            "timestamp": datetime.now().strftime('%H:%M:%S')
                        }, to=self.user_id)
                        socketio.emit('log_update', {
                            "message": f"🤖 رد تلقائي على رسالة في [{chat_title}] | كلمة: '{kw[:30]}'"
                        }, to=self.user_id)
                        break
                    except Exception as e:
                        logger.error(f"Auto-reply send error: {e}")

        except Exception as e:
            logger.error(f"Handle message error: {e}")

    def run_coroutine(self, coro, timeout=30):
        if not self.loop or self.loop.is_closed():
            raise Exception("Event loop not initialized or closed")
        future = asyncio.run_coroutine_threadsafe(coro, self.loop)
        return future.result(timeout=timeout)

    def stop(self):
        self.keep_alive = False
        self.stop_flag.set()
        self.scheduled_stop.set()

    def start_scheduled(self, groups, message, image_path, interval_minutes):
        with USERS_LOCK:
            ud = USERS.get(self.user_id)
            if ud:
                ud.scheduled_active = True
                ud.scheduled_interval = interval_minutes
                ud.scheduled_groups = groups
                ud.scheduled_message = message
                ud.scheduled_image = image_path
                settings = load_settings(self.user_id)
                settings['scheduled_active'] = True
                settings['scheduled_interval'] = interval_minutes
                settings['scheduled_groups'] = groups
                settings['scheduled_message'] = message
                settings['scheduled_image'] = image_path
                save_settings(self.user_id, settings)

        self.scheduled_stop.clear()
        self.scheduled_thread = threading.Thread(
            target=self._scheduled_worker,
            args=(groups, message, image_path, interval_minutes),
            daemon=True
        )
        self.scheduled_thread.start()

    def stop_scheduled(self):
        with USERS_LOCK:
            ud = USERS.get(self.user_id)
            if ud:
                ud.scheduled_active = False
                settings = load_settings(self.user_id)
                settings['scheduled_active'] = False
                save_settings(self.user_id, settings)
        self.scheduled_stop.set()

    async def _send_to_groups(self, groups, message, image_path):
        from telethon import functions
        sent = 0
        errors = 0
        total = len(groups)
        batch_id = str(uuid.uuid4())
        has_media = bool(image_path and os.path.exists(image_path))
        batch_entries = []

        socketio.emit('log_update', {"message": f"📤 بدء الإرسال إلى {total} مجموعة..."}, to=self.user_id)

        for i, group in enumerate(groups):
            try:
                entity_str = group.strip()
                chat = None

                if entity_str.startswith('+') and len(entity_str) > 8:
                    try:
                        result = await self.client(functions.messages.ImportChatInviteRequest(hash=entity_str[1:]))
                        chat = result.chats[0] if hasattr(result, 'chats') and result.chats else None
                    except Exception as je:
                        if 'Already' in str(je) or 'USER_ALREADY' in str(je):
                            async for dialog in self.client.iter_dialogs():
                                if hasattr(dialog.entity, 'username'):
                                    chat = dialog.entity
                                    break
                        else:
                            raise je
                elif entity_str.lstrip('-').isdigit():
                    chat = await self.client.get_entity(int(entity_str))
                else:
                    username = entity_str.lstrip('@')
                    chat = await self.client.get_entity(f"@{username}")

                if chat is None:
                    raise Exception("لم يتم العثور على المجموعة")

                sent_msg = None
                if has_media:
                    sent_msg = await self.client.send_file(chat, image_path, caption=message or "")
                elif message:
                    sent_msg = await self.client.send_message(chat, message)
                else:
                    raise Exception("لا يوجد محتوى للإرسال")

                sent += 1
                chat_name = getattr(chat, 'title', None) or getattr(chat, 'username', entity_str)
                chat_username = getattr(chat, 'username', None)
                chat_id = getattr(chat, 'id', None)
                msg_id = sent_msg.id if sent_msg else None

                if chat_id and msg_id:
                    batch_entries.append({
                        "chat_id": chat_id,
                        "msg_id": msg_id,
                        "chat_title": chat_name,
                        "chat_username": chat_username,
                        "entity_str": entity_str
                    })

                socketio.emit('log_update', {"message": f"✅ [{i+1}/{total}] أُرسل إلى {chat_name}"}, to=self.user_id)
                with USERS_LOCK:
                    ud = USERS.get(self.user_id)
                    if ud:
                        ud.stats['sent'] = ud.stats.get('sent', 0) + 1
                        socketio.emit('stats_update', dict(ud.stats), to=self.user_id)
                await asyncio.sleep(2)

            except Exception as e:
                errors += 1
                socketio.emit('log_update', {"message": f"❌ [{i+1}/{total}] {group}: {str(e)[:80]}"}, to=self.user_id)
                with USERS_LOCK:
                    ud = USERS.get(self.user_id)
                    if ud:
                        ud.stats['errors'] = ud.stats.get('errors', 0) + 1
                        socketio.emit('stats_update', dict(ud.stats), to=self.user_id)
                await asyncio.sleep(1)

        if batch_entries:
            batch_record = {
                "id": batch_id,
                "text": message or "",
                "has_media": has_media,
                "sent_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "sent_count": sent,
                "entries": batch_entries
            }
            with USERS_LOCK:
                ud = USERS.get(self.user_id)
                if ud:
                    ud.sent_batches.append(batch_record)
            socketio.emit('batch_saved', batch_record, to=self.user_id)

        socketio.emit('log_update', {
            "message": f"📊 اكتمل الإرسال: ✅ {sent} ناجح  ❌ {errors} فاشل  من أصل {total}"
        }, to=self.user_id)
        socketio.emit('send_complete', {"sent": sent, "errors": errors, "total": total}, to=self.user_id)

    async def _edit_batch_messages(self, batch_id, new_text):
        with USERS_LOCK:
            ud = USERS.get(self.user_id)
            if not ud:
                return {"ok": False, "msg": "المستخدم غير موجود"}
            batch = next((b for b in ud.sent_batches if b["id"] == batch_id), None)

        if not batch:
            return {"ok": False, "msg": "الدُّفعة غير موجودة"}

        ok_count = 0
        fail_count = 0
        for entry in batch["entries"]:
            try:
                chat_id = entry["chat_id"]
                msg_id = entry["msg_id"]
                await self.client.edit_message(chat_id, msg_id, new_text)
                ok_count += 1
                socketio.emit('log_update', {"message": f"✏️ تم تعديل الرسالة في {entry['chat_title']}"}, to=self.user_id)
                await asyncio.sleep(0.5)
            except Exception as e:
                fail_count += 1
                socketio.emit('log_update', {"message": f"❌ فشل التعديل في {entry.get('chat_title','?')}: {str(e)[:60]}"}, to=self.user_id)

        with USERS_LOCK:
            ud = USERS.get(self.user_id)
            if ud:
                for b in ud.sent_batches:
                    if b["id"] == batch_id:
                        b["text"] = new_text
                        b["edited_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        break

        socketio.emit('batch_edited', {
            "batch_id": batch_id, "new_text": new_text,
            "ok": ok_count, "fail": fail_count
        }, to=self.user_id)
        return {"ok": True, "edited": ok_count, "failed": fail_count}

    async def _delete_batch_messages(self, batch_id):
        with USERS_LOCK:
            ud = USERS.get(self.user_id)
            if not ud:
                return {"ok": False, "msg": "المستخدم غير موجود"}
            batch = next((b for b in ud.sent_batches if b["id"] == batch_id), None)

        if not batch:
            return {"ok": False, "msg": "الدُّفعة غير موجودة"}

        ok_count = 0
        fail_count = 0
        for entry in batch["entries"]:
            try:
                chat_id = entry["chat_id"]
                msg_id = entry["msg_id"]
                await self.client.delete_messages(chat_id, [msg_id])
                ok_count += 1
                socketio.emit('log_update', {"message": f"🗑️ تم حذف الرسالة من {entry['chat_title']}"}, to=self.user_id)
                await asyncio.sleep(0.5)
            except Exception as e:
                fail_count += 1
                socketio.emit('log_update', {"message": f"❌ فشل الحذف من {entry.get('chat_title','?')}: {str(e)[:60]}"}, to=self.user_id)

        with USERS_LOCK:
            ud = USERS.get(self.user_id)
            if ud:
                ud.sent_batches = [b for b in ud.sent_batches if b["id"] != batch_id]

        socketio.emit('batch_deleted', {
            "batch_id": batch_id, "ok": ok_count, "fail": fail_count
        }, to=self.user_id)
        return {"ok": True, "deleted": ok_count, "failed": fail_count}

    async def _search_messages_async(self, query, search_type, exclude_chats):
        import re
        results = []
        try:
            async for dialog in self.client.iter_dialogs():
                chat_id = dialog.entity.id
                chat_username = getattr(dialog.entity, 'username', None)
                chat_title = dialog.name

                skip = False
                for ex in exclude_chats:
                    ex_clean = ex.strip().lstrip('@')
                    if str(chat_id) == ex_clean or (chat_username and chat_username == ex_clean):
                        skip = True
                        break
                if skip:
                    continue

                limit = 500
                async for msg in self.client.iter_messages(dialog.entity, limit=limit):
                    if not msg.text:
                        continue

                    msg_text = msg.text

                    if search_type == 'text':
                        if query and query.lower() not in msg_text.lower():
                            continue
                        results.append({
                            "message_id": msg.id,
                            "chat_title": chat_title,
                            "chat_link": f"https://t.me/{chat_username}" if chat_username else f"https://t.me/c/{chat_id}",
                            "sender": msg.sender_id,
                            "message_text": msg_text[:1000],
                            "date": msg.date.isoformat() if msg.date else datetime.now().isoformat(),
                            "link": None
                        })
                    elif search_type == 'telegram_links':
                        urls = re.findall(r'https?://(?:t\.me|telegram\.me)/[^\s<>]+', msg_text)
                        if not urls:
                            continue
                        for url in urls:
                            results.append({
                                "message_id": msg.id,
                                "chat_title": chat_title,
                                "chat_link": f"https://t.me/{chat_username}" if chat_username else f"https://t.me/c/{chat_id}",
                                "sender": msg.sender_id,
                                "message_text": msg_text[:500],
                                "date": msg.date.isoformat() if msg.date else datetime.now().isoformat(),
                                "link": url
                            })
                    elif search_type == 'all_links':
                        urls = re.findall(r'https?://[^\s<>]+', msg_text)
                        if not urls:
                            continue
                        for url in urls:
                            results.append({
                                "message_id": msg.id,
                                "chat_title": chat_title,
                                "chat_link": f"https://t.me/{chat_username}" if chat_username else f"https://t.me/c/{chat_id}",
                                "sender": msg.sender_id,
                                "message_text": msg_text[:500],
                                "date": msg.date.isoformat() if msg.date else datetime.now().isoformat(),
                                "link": url
                            })

                    if len(results) >= 1000:
                        return results
        except Exception as e:
            logger.error(f"Search error: {e}")
            raise
        return results

    def search_messages(self, query, search_type, exclude_chats):
        if not self.loop:
            raise Exception("Event loop not initialized")
        future = asyncio.run_coroutine_threadsafe(
            self._search_messages_async(query, search_type, exclude_chats),
            self.loop
        )
        return future.result(timeout=120)


def get_or_create_user(user_id):
    with USERS_LOCK:
        if user_id not in USERS:
            ud = UserData(user_id)
            ud.settings = load_settings(user_id)
            ud.auto_replies = ud.settings.get('auto_replies', [])
            if ud.settings.get('phone'):
                ud.phone_number = ud.settings['phone']
            ud.blocked = ud.settings.get('blocked', False)
            ud.disabled = ud.settings.get('disabled', False)
            ud.alerts = ud.settings.get('alerts', [])
            ud.monitoring_active = ud.settings.get('monitoring_active', False)
            ud.is_running = ud.monitoring_active
            ud.scheduled_active = ud.settings.get('scheduled_active', False)
            ud.scheduled_interval = ud.settings.get('scheduled_interval', 0)
            ud.scheduled_groups = ud.settings.get('scheduled_groups', [])
            ud.scheduled_message = ud.settings.get('scheduled_message', '')
            ud.scheduled_image = ud.settings.get('scheduled_image')
            if ud.settings.get('last_seen'):
                try:
                    ud.last_seen = datetime.fromisoformat(ud.settings['last_seen'])
                except:
                    pass
            USERS[user_id] = ud
        return USERS[user_id]


VALID_SLOTS = list(PREDEFINED_USERS.keys())

def get_visitor_id():
    vid = session.get('visitor_id')
    if not vid:
        vid = str(uuid.uuid4()).replace('-', '')
        session['visitor_id'] = vid
    return vid

def get_current_slot():
    slot = session.get('user_slot', 'user_1')
    if slot not in VALID_SLOTS:
        slot = 'user_1'
        session['user_slot'] = slot
    return slot

def get_current_user_id():
    vid = get_visitor_id()
    slot = get_current_slot()
    return f"{vid}__{slot}"

def get_slot_from_uid(uid):
    if '__' in uid:
        return uid.split('__', 1)[1]
    return uid if uid in VALID_SLOTS else 'user_1'

def update_last_seen(user_id):
    with USERS_LOCK:
        ud = USERS.get(user_id)
        if ud:
            ud.last_seen = datetime.now()
            settings = load_settings(user_id)
            settings['last_seen'] = ud.last_seen.isoformat()
            save_settings(user_id, settings)

def ensure_client_running(uid):
    ud = get_or_create_user(uid)
    if ud.client_manager is None:
        ud.client_manager = TelegramClientManager(uid)
        logger.info(f"Created new client manager for {uid}")

    if ud.client_manager.thread and ud.client_manager.thread.is_alive() and ud.client_manager.is_ready.is_set():
        return True

    def start_in_background():
        ud.client_manager.start_client_thread()

    threading.Thread(target=start_in_background, daemon=True).start()
    return True


@app.after_request
def add_no_cache(response):
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response


@app.route("/sw.js")
def service_worker():
    response = send_from_directory('static', 'sw.js')
    response.headers['Content-Type'] = 'application/javascript'
    response.headers['Service-Worker-Allowed'] = '/'
    response.headers['Cache-Control'] = 'no-cache'
    return response


@app.route("/manifest.json")
def manifest():
    return send_from_directory('static', 'manifest.json', mimetype='application/manifest+json')


@app.route("/")
def index():
    uid = get_current_user_id()
    slot = get_current_slot()
    get_or_create_user(uid)
    settings = load_settings(uid)
    settings['api_configured'] = bool(API_ID and API_HASH)
    return render_template('index.html',
                           settings=settings,
                           predefined_users=PREDEFINED_USERS,
                           current_user_id=slot,
                           current_user_slot=slot)


# ========== مسارات API الرئيسية ==========
@app.route("/api/get_login_status")
def api_get_login_status():
    uid = get_current_user_id()
    ud = get_or_create_user(uid)
    if ud.phone_number and not ud.authenticated:
        ensure_client_running(uid)
        ud = get_or_create_user(uid)
    return jsonify({
        "logged_in": ud.authenticated,
        "connected": ud.connected,
        "awaiting_code": ud.awaiting_code,
        "awaiting_password": ud.awaiting_password,
        "is_running": ud.is_running,
        "monitoring_active": ud.monitoring_active,
        "scheduled_active": ud.scheduled_active,
        "phone": ud.phone_number or "",
        "telegram_name": ud.telegram_name or ""
    })


@app.route("/api/get_stats")
def api_get_stats():
    uid = get_current_user_id()
    ud = get_or_create_user(uid)
    stats = {
        "sent": ud.stats.get("sent", 0),
        "errors": ud.stats.get("errors", 0),
        "alerts": ud.stats.get("alerts", 0),
        "replies": ud.stats.get("replies", 0),
    }
    return jsonify({"success": True, **stats})


@app.route("/api/parse_input", methods=["POST"])
def api_parse_input():
    data = request.json or {}
    raw = data.get('text', '')
    mode = data.get('mode', 'groups')
    if not raw.strip():
        return jsonify({"success": False, "items": [], "count": 0})
    if mode == 'keywords':
        result = parse_keywords(raw)
    else:
        result = parse_entities(raw)
    return jsonify({"success": True, "items": result, "count": len(result)})


@app.route("/api/get_settings")
def api_get_settings():
    uid = get_current_user_id()
    settings = load_settings(uid)
    return jsonify({"success": True, "settings": settings})


@app.route("/api/get_auto_replies")
def api_get_auto_replies():
    uid = get_current_user_id()
    settings = load_settings(uid)
    return jsonify({"success": True, "auto_replies": settings.get('auto_replies', [])})


@app.route("/api/switch_user", methods=["POST"])
def api_switch_user():
    data = request.json or {}
    new_slot = data.get('user_id')
    if not new_slot or new_slot not in VALID_SLOTS:
        return jsonify({"success": False, "message": "مستخدم غير صالح"})
    session['user_slot'] = new_slot
    session.permanent = True
    new_uid = get_current_user_id()
    ud = get_or_create_user(new_uid)
    if ud.phone_number:
        ensure_client_running(new_uid)
        ud = get_or_create_user(new_uid)

    settings = load_settings(new_uid)
    tg_name = ud.telegram_name or settings.get('telegram_name') or ''
    return jsonify({
        "success": True,
        "message": f"✅ تم التبديل إلى {tg_name or PREDEFINED_USERS[new_slot]['name']}",
        "settings": settings,
        "logged_in": ud.authenticated,
        "awaiting_code": ud.awaiting_code,
        "awaiting_password": ud.awaiting_password,
        "is_running": ud.is_running,
        "telegram_name": tg_name
    })


@app.route("/api/save_login", methods=["POST"])
def api_save_login():
    uid = get_current_user_id()
    data = request.json or {}
    phone = data.get('phone', '').strip()

    if not phone:
        return jsonify({"success": False, "message": "أدخل رقم الهاتف"})

    if not API_ID or not API_HASH:
        return jsonify({"success": False, "message": "⚠️ TELEGRAM_API_ID و TELEGRAM_API_HASH غير محددة"})

    try:
        from telethon.errors import FloodWaitError

        ud = get_or_create_user(uid)
        socketio.emit('log_update', {"message": "🔄 جارٍ إعداد الاتصال..."}, to=uid)

        if not ud.client_manager:
            ud.client_manager = TelegramClientManager(uid)

        if not ud.client_manager.start_client_thread():
            return jsonify({"success": False, "message": "❌ فشل في تشغيل العميل"})

        is_auth = ud.client_manager.run_coroutine(ud.client_manager.client.is_user_authorized())

        if is_auth:
            with USERS_LOCK:
                ud.authenticated = True
                ud.connected = True
                ud.phone_number = phone
            settings = load_settings(uid)
            settings['phone'] = phone
            save_settings(uid, settings)
            try:
                me = ud.client_manager.run_coroutine(ud.client_manager.client.get_me())
                if me:
                    tg_name = (getattr(me, 'first_name', '') or '') + (' ' + (getattr(me, 'last_name', '') or '')).rstrip()
                    tg_name = tg_name.strip()
                    with USERS_LOCK:
                        ud.telegram_name = tg_name
                    settings['telegram_name'] = tg_name
                    save_settings(uid, settings)
                    socketio.emit('telegram_name_update', {'name': tg_name}, to=uid)
            except Exception as me_err:
                logger.warning(f"get_me error: {me_err}")
            socketio.emit('log_update', {"message": "✅ تم الدخول تلقائياً (جلسة محفوظة)"}, to=uid)
            return jsonify({"success": True, "message": "✅ أنت مسجل دخول بالفعل", "status": "already_authorized"})

        socketio.emit('log_update', {"message": f"📱 إرسال كود إلى {phone}..."}, to=uid)

        try:
            sent = ud.client_manager.run_coroutine(ud.client_manager.client.send_code_request(phone))
        except FloodWaitError as e:
            return jsonify({"success": False, "message": f"⏳ انتظر {e.seconds} ثانية"})

        with USERS_LOCK:
            ud.awaiting_code = True
            ud.phone_code_hash = sent.phone_code_hash
            ud.phone_number = phone
            ud.connected = True

        settings = load_settings(uid)
        settings['phone'] = phone
        save_settings(uid, settings)

        socketio.emit('log_update', {"message": "📱 تم إرسال كود التحقق"}, to=uid)

        try:
            asyncio.run_coroutine_threadsafe(
                ud.client_manager._start_code_listener(),
                ud.client_manager.loop
            )
        except Exception as cl_err:
            logger.warning(f"Code listener start error: {cl_err}")

        return jsonify({"success": True, "message": "📱 تم إرسال كود التحقق إلى هاتفك", "status": "code_sent"})

    except Exception as e:
        logger.error(f"Login error: {e}")
        return jsonify({"success": False, "message": f"❌ خطأ: {str(e)}"})


@app.route("/api/submit_android_code", methods=["POST"])
def api_submit_android_code():
    data = request.json or {}
    code = data.get('code', '').strip()
    uid = get_current_user_id()
    if not code:
        return jsonify({"success": False, "message": "الكود مطلوب"})
    if not re.match(r'^\d{5,6}$', code):
        return jsonify({"success": False, "message": "صيغة الكود غير صحيحة"})

    ud = get_or_create_user(uid)
    with USERS_LOCK:
        ud.pending_auto_code = code

    socketio.emit('log_update', {"message": f"📲 تم استلام كود التحقق: {code}"}, to=uid)

    if ud.awaiting_code:
        def auto_verify():
            with app.app_context():
                try:
                    result = perform_auto_verification(uid, code)
                    if result.get('success'):
                        socketio.emit('log_update', {"message": "✅ تم التحقق التلقائي بنجاح!"}, to=uid)
                except Exception as e:
                    logger.error(f"Auto verification error: {e}")

        threading.Thread(target=auto_verify, daemon=True).start()
        return jsonify({"success": True, "message": "تم استلام الكود، جارٍ التحقق التلقائي..."})

    return jsonify({"success": True, "message": "تم استلام الكود وحفظه"})


def perform_auto_verification(uid, code):
    try:
        from telethon.errors import SessionPasswordNeededError

        ud = get_or_create_user(uid)
        if not ud.client_manager or not ud.awaiting_code:
            return {"success": False, "message": "لا يوجد طلب كود نشط"}

        user = ud.client_manager.run_coroutine(
            ud.client_manager.client.sign_in(ud.phone_number, code, phone_code_hash=ud.phone_code_hash)
        )

        with USERS_LOCK:
            ud.authenticated = True
            ud.connected = True
            ud.awaiting_code = False
            ud.pending_auto_code = None

        ud.client_manager.run_coroutine(ud.client_manager._register_event_handlers())

        try:
            me = ud.client_manager.run_coroutine(ud.client_manager.client.get_me())
            if me:
                tg_name = (getattr(me, 'first_name', '') or '') + (' ' + (getattr(me, 'last_name', '') or '')).rstrip()
                tg_name = tg_name.strip()
                with USERS_LOCK:
                    ud.telegram_name = tg_name
                settings = load_settings(uid)
                settings['telegram_name'] = tg_name
                save_settings(uid, settings)
                socketio.emit('telegram_name_update', {'name': tg_name}, to=uid)
        except Exception as me_err:
            logger.warning(f"get_me error: {me_err}")

        socketio.emit('log_update', {"message": "✅ تم تسجيل الدخول بنجاح"}, to=uid)
        return {"success": True, "message": "تم التحقق"}

    except Exception as e:
        err_name = type(e).__name__
        if 'SessionPasswordNeeded' in err_name:
            with USERS_LOCK:
                ud = USERS.get(uid)
                if ud:
                    ud.awaiting_code = False
                    ud.awaiting_password = True
            socketio.emit('log_update', {"message": "🔒 مطلوب كلمة مرور التحقق بخطوتين"}, to=uid)
            return {"success": False, "message": "مطلوب كلمة مرور"}
        elif 'PhoneCodeInvalid' in err_name:
            return {"success": False, "message": "الكود غير صحيح"}
        return {"success": False, "message": str(e)}


@app.route("/api/verify_code", methods=["POST"])
def api_verify_code():
    uid = get_current_user_id()
    data = request.json or {}
    code = data.get('code', '').strip()

    if not code:
        ud = get_or_create_user(uid)
        with USERS_LOCK:
            if ud.pending_auto_code:
                code = ud.pending_auto_code
            else:
                return jsonify({"success": False, "message": "أدخل كود التحقق"})

    try:
        from telethon.errors import SessionPasswordNeededError

        ud = get_or_create_user(uid)
        if not ud.client_manager or not ud.awaiting_code:
            return jsonify({"success": False, "message": "❌ لا يوجد طلب كود نشط"})

        user = ud.client_manager.run_coroutine(
            ud.client_manager.client.sign_in(ud.phone_number, code, phone_code_hash=ud.phone_code_hash)
        )

        with USERS_LOCK:
            ud.authenticated = True
            ud.connected = True
            ud.awaiting_code = False
            ud.pending_auto_code = None

        ud.client_manager.run_coroutine(ud.client_manager._register_event_handlers())

        try:
            me = ud.client_manager.run_coroutine(ud.client_manager.client.get_me())
            if me:
                tg_name = (getattr(me, 'first_name', '') or '') + (' ' + (getattr(me, 'last_name', '') or '')).rstrip()
                tg_name = tg_name.strip()
                with USERS_LOCK:
                    ud.telegram_name = tg_name
                settings = load_settings(uid)
                settings['telegram_name'] = tg_name
                save_settings(uid, settings)
                socketio.emit('telegram_name_update', {'name': tg_name}, to=uid)
        except Exception as me_err:
            logger.warning(f"get_me error: {me_err}")

        socketio.emit('log_update', {"message": "✅ تم تسجيل الدخول بنجاح"}, to=uid)
        return jsonify({"success": True, "message": "✅ تم تسجيل الدخول بنجاح", "status": "success"})

    except Exception as e:
        err_name = type(e).__name__
        if 'SessionPasswordNeeded' in err_name:
            with USERS_LOCK:
                ud = USERS.get(uid)
                if ud:
                    ud.awaiting_code = False
                    ud.awaiting_password = True
            return jsonify({"success": True, "message": "🔒 أدخل كلمة مرور التحقق بخطوتين", "status": "password_required"})
        elif 'PhoneCodeInvalid' in err_name:
            return jsonify({"success": False, "message": "❌ كود غير صحيح"})
        elif 'PhoneCodeExpired' in err_name:
            return jsonify({"success": False, "message": "❌ انتهت صلاحية الكود"})
        return jsonify({"success": False, "message": f"❌ {str(e)}", "status": "error"})


@app.route("/api/verify_password", methods=["POST"])
def api_verify_password():
    uid = get_current_user_id()
    data = request.json or {}
    password = data.get('password', '')

    if not password:
        return jsonify({"success": False, "message": "أدخل كلمة المرور"})

    try:
        from telethon.errors import PasswordHashInvalidError

        ud = get_or_create_user(uid)
        if not ud.client_manager:
            return jsonify({"success": False, "message": "❌ العميل غير متصل"})

        ud.client_manager.run_coroutine(
            ud.client_manager.client.sign_in(password=password)
        )

        with USERS_LOCK:
            ud.authenticated = True
            ud.connected = True
            ud.awaiting_password = False

        ud.client_manager.run_coroutine(ud.client_manager._register_event_handlers())

        try:
            me = ud.client_manager.run_coroutine(ud.client_manager.client.get_me())
            if me:
                tg_name = (getattr(me, 'first_name', '') or '') + (' ' + (getattr(me, 'last_name', '') or '')).rstrip()
                tg_name = tg_name.strip()
                with USERS_LOCK:
                    ud.telegram_name = tg_name
                settings = load_settings(uid)
                settings['telegram_name'] = tg_name
                save_settings(uid, settings)
                socketio.emit('telegram_name_update', {'name': tg_name}, to=uid)
        except Exception as me_err:
            logger.warning(f"get_me error: {me_err}")

        socketio.emit('log_update', {"message": "✅ تم التحقق من كلمة المرور"}, to=uid)
        return jsonify({"success": True, "message": "✅ تم تسجيل الدخول بنجاح"})

    except Exception as e:
        err_name = type(e).__name__
        if 'PasswordHashInvalid' in err_name:
            return jsonify({"success": False, "message": "❌ كلمة المرور غير صحيحة"})
        return jsonify({"success": False, "message": f"❌ {str(e)}"})


@app.route("/api/reset_login", methods=["POST"])
def api_reset_login():
    uid = get_current_user_id()
    try:
        ud = get_or_create_user(uid)
        if ud.client_manager:
            ud.client_manager.stop()
            ud.client_manager = None

        session_file = os.path.join(SESSIONS_DIR, f"{uid}_session.session")
        if os.path.exists(session_file):
            os.remove(session_file)

        with USERS_LOCK:
            ud.authenticated = False
            ud.connected = False
            ud.awaiting_code = False
            ud.awaiting_password = False
            ud.phone_code_hash = None
            ud.is_running = False
            ud.monitoring_active = False
            ud.telegram_name = None
            ud.pending_auto_code = None

        settings = load_settings(uid)
        settings.pop('telegram_name', None)
        save_settings(uid, settings)

        socketio.emit('log_update', {"message": "🔓 تم تسجيل الخروج"}, to=uid)
        return jsonify({"success": True, "message": "✅ تم تسجيل الخروج"})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)})


@app.route("/api/save_settings", methods=["POST"])
def api_save_settings():
    uid = get_current_user_id()
    data = request.json or {}
    settings = load_settings(uid)
    settings.update(data)
    save_settings(uid, settings)
    with USERS_LOCK:
        ud = USERS.get(uid)
        if ud:
            ud.settings = settings
    return jsonify({"success": True, "message": "✅ تم حفظ الإعدادات"})


@app.route("/api/save_auto_replies", methods=["POST"])
def api_save_auto_replies():
    uid = get_current_user_id()
    data = request.json or {}
    auto_replies = data.get('auto_replies', [])
    settings = load_settings(uid)
    settings['auto_replies'] = auto_replies
    save_settings(uid, settings)
    with USERS_LOCK:
        ud = USERS.get(uid)
        if ud:
            ud.auto_replies = auto_replies
            ud.settings = settings
    return jsonify({"success": True, "message": f"✅ تم حفظ {len(auto_replies)} قاعدة رد تلقائي"})


@app.route("/api/upload_image", methods=["POST"])
def api_upload_image():
    uid = get_current_user_id()
    if 'image' not in request.files:
        return jsonify({"success": False, "message": "لا توجد صورة"})

    file = request.files['image']
    if not file.filename:
        return jsonify({"success": False, "message": "اختر ملفاً"})

    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ['.jpg', '.jpeg', '.png', '.gif', '.webp']:
        return jsonify({"success": False, "message": "صيغة غير مدعومة"})

    filename = f"{uid}_{int(time.time())}{ext}"
    filepath = os.path.join(UPLOADS_DIR, filename)
    file.save(filepath)

    settings = load_settings(uid)
    settings['image_path'] = filepath
    settings['image_filename'] = file.filename
    save_settings(uid, settings)

    with USERS_LOCK:
        ud = USERS.get(uid)
        if ud:
            ud.settings = settings

    return jsonify({"success": True, "message": "✅ تم رفع الصورة", "filepath": filepath})


@app.route("/api/remove_image", methods=["POST"])
def api_remove_image():
    uid = get_current_user_id()
    settings = load_settings(uid)
    img = settings.get('image_path')
    if img and os.path.exists(img):
        try:
            os.remove(img)
        except:
            pass
    settings.pop('image_path', None)
    settings.pop('image_filename', None)
    save_settings(uid, settings)
    return jsonify({"success": True, "message": "✅ تم حذف الصورة"})


@app.route("/api/reset_stats", methods=["POST"])
def api_reset_stats():
    uid = get_current_user_id()
    ud = get_or_create_user(uid)
    with USERS_LOCK:
        ud.stats = {"sent": 0, "errors": 0, "alerts": 0, "replies": 0}
    socketio.emit('stats_update', dict(ud.stats), to=uid)
    return jsonify({"success": True, "message": "✅ تم إعادة تعيين الإحصائيات"})


@app.route("/api/sent_batches", methods=["GET"])
def api_sent_batches():
    uid = get_current_user_id()
    ud = get_or_create_user(uid)
    with USERS_LOCK:
        batches = list(ud.sent_batches)
    result = []
    for b in reversed(batches):
        result.append({
            "id": b["id"],
            "text": b["text"],
            "has_media": b.get("has_media", False),
            "sent_at": b["sent_at"],
            "edited_at": b.get("edited_at"),
            "group_count": len(b["entries"]),
            "groups": [{"title": e["chat_title"]} for e in b["entries"]]
        })
    return jsonify({"success": True, "batches": result})


@app.route("/api/edit_batch", methods=["POST"])
def api_edit_batch():
    uid = get_current_user_id()
    ud = get_or_create_user(uid)
    if not ud.authenticated:
        return jsonify({"success": False, "message": "❌ يجب تسجيل الدخول أولاً"})
    data = request.json or {}
    batch_id = data.get("batch_id", "")
    new_text = data.get("new_text", "")
    if not batch_id or not new_text:
        return jsonify({"success": False, "message": "❌ بيانات ناقصة"})
    if not ud.client_manager:
        return jsonify({"success": False, "message": "❌ الاتصال غير جاهز"})

    def run_edit():
        try:
            ud.client_manager.run_coroutine(
                ud.client_manager._edit_batch_messages(batch_id, new_text),
                timeout=120
            )
        except Exception as e:
            socketio.emit('log_update', {"message": f"❌ خطأ في التعديل: {str(e)[:100]}"}, to=uid)

    threading.Thread(target=run_edit, daemon=True).start()
    return jsonify({"success": True, "message": "⏳ جارٍ تعديل الرسائل..."})


@app.route("/api/delete_batch", methods=["POST"])
def api_delete_batch():
    uid = get_current_user_id()
    ud = get_or_create_user(uid)
    if not ud.authenticated:
        return jsonify({"success": False, "message": "❌ يجب تسجيل الدخول أولاً"})
    data = request.json or {}
    batch_id = data.get("batch_id", "")
    if not batch_id:
        return jsonify({"success": False, "message": "❌ batch_id مطلوب"})
    if not ud.client_manager:
        return jsonify({"success": False, "message": "❌ الاتصال غير جاهز"})

    def run_delete():
        try:
            ud.client_manager.run_coroutine(
                ud.client_manager._delete_batch_messages(batch_id),
                timeout=120
            )
        except Exception as e:
            socketio.emit('log_update', {"message": f"❌ خطأ في الحذف: {str(e)[:100]}"}, to=uid)

    threading.Thread(target=run_delete, daemon=True).start()
    return jsonify({"success": True, "message": "⏳ جارٍ حذف الرسائل..."})


@app.route("/api/send_now", methods=["POST"])
def api_send_now():
    uid = get_current_user_id()
    ud = get_or_create_user(uid)

    if not ensure_client_running(uid):
        return jsonify({"success": False, "message": "❌ فشل في تشغيل العميل"})

    ud = get_or_create_user(uid)
    if not ud.authenticated:
        return jsonify({"success": False, "message": "❌ يجب تسجيل الدخول أولاً"})

    data = request.json or {}
    raw_groups = data.get('raw_groups', '')
    groups = data.get('groups', [])
    message = data.get('message', '')

    if raw_groups and not groups:
        groups = parse_entities(raw_groups)

    if not groups:
        return jsonify({"success": False, "message": "❌ لم يتم العثور على مجموعات"})

    if not message:
        settings = load_settings(uid)
        if not settings.get('image_path'):
            return jsonify({"success": False, "message": "❌ أدخل رسالة أو ارفع صورة"})

    settings = load_settings(uid)
    image_path = settings.get('image_path')

    if not ud.client_manager:
        return jsonify({"success": False, "message": "❌ يجب تسجيل الدخول أولاً"})

    def send_async():
        try:
            ud.client_manager.run_coroutine(
                ud.client_manager._send_to_groups(groups, message, image_path),
                timeout=300
            )
        except Exception as e:
            socketio.emit('log_update', {"message": f"❌ خطأ في الإرسال: {str(e)[:150]}"}, to=uid)

    threading.Thread(target=send_async, daemon=True).start()
    return jsonify({"success": True, "message": f"✅ جارٍ الإرسال إلى {len(groups)} مجموعة..."})


# ========== دالة بدء المراقبة (المعدلة) ==========
@app.route("/api/start_monitoring", methods=["POST"])
def api_start_monitoring():
    uid = get_current_user_id()
    ud = get_or_create_user(uid)

    if not ensure_client_running(uid):
        return jsonify({"success": False, "message": "❌ فشل في تشغيل العميل"})

    # انتظر حتى يصبح العميل جاهزاً ومصادقاً (لمدة تصل إلى 5 ثوانٍ)
    for _ in range(10):
        ud = get_or_create_user(uid)
        if ud.authenticated and ud.client_manager and ud.client_manager.client and ud.client_manager.client.is_connected():
            break
        time.sleep(0.5)
    else:
        return jsonify({"success": False, "message": "❌ العميل غير جاهز أو غير موثّق، حاول مرة أخرى"})

    # تحديث الإعدادات من الملف لضمان أحدث الكلمات والمجموعات
    fresh_settings = load_settings(uid)
    with USERS_LOCK:
        ud.monitoring_active = True
        ud.is_running = True
        ud.settings = fresh_settings

    # تأكد من حفظ الإعدادات
    save_settings(uid, fresh_settings)

    # تأكد من بدء تشغيل البوت التعليمي إذا كان مفعل
    bot = get_learning_bot(uid)
    if bot and fresh_settings.get('learning_bot_active', False):
        bot.is_monitoring = True
        if ud.client_manager and ud.client_manager.client and ud.client_manager.client.is_connected():
            asyncio.run_coroutine_threadsafe(
                bot.start_with_client(ud.client_manager.client),
                ud.client_manager.loop
            )

    watch_words = fresh_settings.get('watch_words', [])
    socketio.emit('log_update', {
        "message": f"🚀 بدأت المراقبة - {len(watch_words)} كلمة مراقبة"
    }, to=uid)
    socketio.emit('monitoring_status', {"is_running": True, "monitoring_active": True}, to=uid)
    return jsonify({"success": True, "message": f"✅ تم تشغيل المراقبة"})


@app.route("/api/stop_monitoring", methods=["POST"])
def api_stop_monitoring():
    uid = get_current_user_id()
    ud = get_or_create_user(uid)
    with USERS_LOCK:
        ud.monitoring_active = False
        ud.is_running = False
    socketio.emit('log_update', {"message": "⏹ تم إيقاف المراقبة"}, to=uid)
    socketio.emit('monitoring_status', {"is_running": False, "monitoring_active": False}, to=uid)
    return jsonify({"success": True, "message": "✅ تم إيقاف المراقبة"})


# ========== مسارات الإرسال المتكرر ==========
@app.route("/api/start_scheduled", methods=["POST"])
def api_start_scheduled():
    uid = get_current_user_id()
    ud = get_or_create_user(uid)

    if not ensure_client_running(uid):
        return jsonify({"success": False, "message": "❌ فشل في تشغيل العميل"})

    ud = get_or_create_user(uid)
    if not ud.authenticated:
        return jsonify({"success": False, "message": "❌ يجب تسجيل الدخول أولاً"})

    data = request.json or {}
    groups = data.get('groups', [])
    message = data.get('message', '')
    interval = data.get('interval')
    if interval is None:
        settings = load_settings(uid)
        interval = settings.get('scheduled_interval', 60)
    else:
        interval = int(interval)

    if not groups:
        return jsonify({"success": False, "message": "❌ أضف مجموعات أولاً"})

    settings = load_settings(uid)
    image_path = settings.get('image_path')

    if not ud.client_manager:
        return jsonify({"success": False, "message": "❌ يجب تسجيل الدخول أولاً"})

    ud.client_manager.start_repeat_sending(groups, message, image_path, interval)
    socketio.emit('repeat_status_update', {
        "active": True,
        "interval": interval,
        "groups_count": len(groups)
    }, to=uid)
    return jsonify({"success": True, "message": f"✅ بدأ الإرسال المتكرر كل {interval} دقيقة"})


@app.route("/api/stop_scheduled", methods=["POST"])
def api_stop_scheduled():
    uid = get_current_user_id()
    ud = get_or_create_user(uid)
    if ud.client_manager:
        ud.client_manager.stop_repeat_sending()
    socketio.emit('repeat_status_update', {"active": False, "interval": 0, "groups_count": 0}, to=uid)
    return jsonify({"success": True, "message": "✅ تم إيقاف الإرسال المتكرر"})


@app.route("/api/get_repeat_status", methods=["GET"])
def api_get_repeat_status():
    uid = get_current_user_id()
    ud = get_or_create_user(uid)
    if ud.client_manager:
        status = ud.client_manager.get_repeat_status()
        return jsonify({"success": True, **status})
    return jsonify({"success": True, "active": False, "interval": 0, "groups_count": 0})


@app.route("/api/start_repeat_from_saved", methods=["POST"])
def api_start_repeat_from_saved():
    uid = get_current_user_id()
    ud = get_or_create_user(uid)

    if not ensure_client_running(uid):
        return jsonify({"success": False, "message": "❌ فشل في تشغيل العميل"})

    ud = get_or_create_user(uid)
    if not ud.authenticated:
        return jsonify({"success": False, "message": "❌ يجب تسجيل الدخول أولاً"})

    settings = load_settings(uid)
    groups = settings.get('groups', [])
    message = settings.get('message', '')
    interval = settings.get('scheduled_interval', 60)
    image_path = settings.get('image_path')

    if not groups:
        return jsonify({"success": False, "message": "❌ لا توجد مجموعات محفوظة في الإعدادات"})

    if not ud.client_manager:
        return jsonify({"success": False, "message": "❌ الاتصال غير جاهز"})

    ud.client_manager.start_repeat_sending(groups, message, image_path, interval)
    socketio.emit('repeat_status_update', {
        "active": True,
        "interval": interval,
        "groups_count": len(groups)
    }, to=uid)
    return jsonify({"success": True, "message": f"✅ بدأ الإرسال المتكرر كل {interval} دقيقة"})


@app.route("/api/join_group", methods=["POST"])
def api_join_group():
    uid = get_current_user_id()
    ud = get_or_create_user(uid)

    if not ensure_client_running(uid):
        return jsonify({"success": False, "message": "❌ فشل في تشغيل العميل"})

    ud = get_or_create_user(uid)
    if not ud.authenticated:
        return jsonify({"success": False, "message": "❌ يجب تسجيل الدخول أولاً"})

    data = request.json or {}
    link = data.get('link', '').strip()

    if not link:
        return jsonify({"success": False, "message": "أدخل رابط المجموعة"})

    async def do_join():
        from telethon import functions
        try:
            if 't.me/+' in link or 'joinchat' in link:
                hash_part = link.split('+')[-1] if '+' in link else link.split('/')[-1]
                await ud.client_manager.client(functions.messages.ImportChatInviteRequest(hash=hash_part))
            else:
                entity = link.split('/')[-1]
                await ud.client_manager.client(functions.channels.JoinChannelRequest(channel=entity))
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    try:
        result = ud.client_manager.run_coroutine(do_join())
        if result['success']:
            socketio.emit('log_update', {"message": f"✅ تم الانضمام إلى {link}"}, to=uid)
            return jsonify({"success": True, "message": "✅ تم الانضمام بنجاح"})
        else:
            return jsonify({"success": False, "message": f"❌ {result.get('error', 'خطأ')}"})
    except Exception as e:
        return jsonify({"success": False, "message": f"❌ {str(e)}"})


@app.route("/api/parse_join_links", methods=["POST"])
def api_parse_join_links():
    data = request.json or {}
    raw = data.get('raw', '')
    entities = parse_entities(raw)

    result = []
    seen = set()
    for e in entities:
        key = e.lower().lstrip('@+')
        if key not in seen:
            seen.add(key)
            if e.startswith('+'):
                kind = 'invite'
                label = f'رابط دعوة: ...{e[-8:]}'
            elif e.lstrip('-').isdigit():
                kind = 'id'
                label = f'ID: {e}'
            else:
                kind = 'username'
                label = f'@{e.lstrip("@")}'
            result.append({"entity": e, "kind": kind, "label": label})

    return jsonify({"success": True, "count": len(result), "links": result})


@app.route("/api/bulk_join", methods=["POST"])
def api_bulk_join():
    uid = get_current_user_id()
    ud = get_or_create_user(uid)

    if not ensure_client_running(uid):
        return jsonify({"success": False, "message": "❌ فشل في تشغيل العميل"})

    ud = get_or_create_user(uid)
    if not ud.authenticated:
        return jsonify({"success": False, "message": "❌ يجب تسجيل الدخول أولاً"})

    data = request.json or {}
    links = data.get('links', [])

    if not links:
        return jsonify({"success": False, "message": "❌ لا توجد روابط"})
    if not ud.client_manager:
        return jsonify({"success": False, "message": "❌ الاتصال غير جاهز"})

    async def do_bulk_join():
        from telethon import functions
        ok = skip = fail = 0
        total = len(links)
        for i, item in enumerate(links):
            entity_str = item.get('entity', '').strip()
            label = item.get('label', entity_str)
            try:
                if entity_str.startswith('+'):
                    try:
                        await ud.client_manager.client(
                            functions.messages.ImportChatInviteRequest(hash=entity_str[1:])
                        )
                        ok += 1
                        msg = f"✅ [{i+1}/{total}] {label}"
                    except Exception as je:
                        if 'Already' in str(je) or 'USER_ALREADY' in str(je):
                            skip += 1
                            msg = f"⚠️ [{i+1}/{total}] مسجّل مسبقاً: {label}"
                        else:
                            raise je
                elif entity_str.lstrip('-').isdigit():
                    chat = await ud.client_manager.client.get_entity(int(entity_str))
                    await ud.client_manager.client(functions.channels.JoinChannelRequest(channel=chat))
                    ok += 1
                    msg = f"✅ [{i+1}/{total}] {label}"
                else:
                    username = entity_str.lstrip('@')
                    await ud.client_manager.client(functions.channels.JoinChannelRequest(channel=username))
                    ok += 1
                    msg = f"✅ [{i+1}/{total}] @{username}"
                socketio.emit('log_update', {"message": msg}, to=uid)
                socketio.emit('join_progress', {"index": i+1, "total": total, "ok": ok, "skip": skip, "fail": fail}, to=uid)
                await asyncio.sleep(2)

            except Exception as e:
                fail += 1
                err = str(e)
                if 'Already' in err or 'USER_ALREADY' in err:
                    skip += 1
                    fail -= 1
                    socketio.emit('log_update', {"message": f"⚠️ [{i+1}/{total}] مسجّل: {label}"}, to=uid)
                else:
                    socketio.emit('log_update', {"message": f"❌ [{i+1}/{total}] {label}: {err[:60]}"}, to=uid)
                socketio.emit('join_progress', {"index": i+1, "total": total, "ok": ok, "skip": skip, "fail": fail}, to=uid)
                await asyncio.sleep(1)

        socketio.emit('bulk_join_done', {"ok": ok, "skip": skip, "fail": fail, "total": total}, to=uid)
        socketio.emit('log_update', {
            "message": f"🏁 اكتمل: ✅ {ok} | ⚠️ {skip} مسبقاً | ❌ {fail} فاشل"
        }, to=uid)

    def run_bulk():
        try:
            ud.client_manager.run_coroutine(do_bulk_join(), timeout=600)
        except Exception as e:
            socketio.emit('log_update', {"message": f"❌ خطأ: {str(e)[:100]}"}, to=uid)

    threading.Thread(target=run_bulk, daemon=True).start()
    return jsonify({"success": True, "message": f"⏳ جارٍ الانضمام إلى {len(links)} مجموعة..."})


# ========== مسارات البوت التعليمي ==========
@app.route("/api/learning/toggle", methods=["POST"])
def api_learning_toggle():
    uid = get_current_user_id()
    ud = get_or_create_user(uid)

    if not ud.authenticated or not ud.client_manager:
        return jsonify({"success": False, "message": "يجب تسجيل الدخول أولاً"})

    bot = get_learning_bot(uid)
    bot.is_monitoring = not bot.is_monitoring

    if bot.is_monitoring and not bot.client:
        async def setup_bot():
            await bot.start_with_client(ud.client_manager.client)
        try:
            ud.client_manager.run_coroutine(setup_bot())
            ud.client_manager.learning_bot = bot
        except Exception as e:
            logger.error(f"Failed to start learning bot: {e}")
            return jsonify({"success": False, "message": str(e)})

    state = "يعمل" if bot.is_monitoring else "متوقف"
    socketio.emit('log_update', {"message": f"🤖 البوت التعليمي الآن {state}"}, to=uid)
    return jsonify({"success": True, "active": bot.is_monitoring, "message": f"البوت الآن {state}"})


@app.route("/api/learning/toggle_public", methods=["POST"])
def api_learning_toggle_public():
    uid = get_current_user_id()
    bot = get_learning_bot(uid)
    new_state = bot.toggle_reply_in_groups()
    state_text = "مفعل" if new_state else "معطل"
    socketio.emit('log_update', {"message": f"🤖 الرد في المجموعات {state_text}"}, to=uid)
    return jsonify({"success": True, "reply_in_groups": new_state, "message": f"الرد في المجموعات {state_text}"})


@app.route("/api/learning/status")
def api_learning_status():
    uid = get_current_user_id()
    bot = get_learning_bot(uid)
    return jsonify({"success": True, "active": bot.is_monitoring, "reply_in_groups": bot.reply_in_groups, "unknown_count": len(bot.unknown_requests)})


@app.route("/api/learning/services")
def api_learning_services():
    uid = get_current_user_id()
    bot = get_learning_bot(uid)
    return jsonify({"success": True, "services": bot.get_services()})


@app.route("/api/learning/teach", methods=["POST"])
def api_learning_teach():
    uid = get_current_user_id()
    data = request.json or {}
    name = data.get('service', '').strip()
    desc = data.get('description', '').strip()
    questions = data.get('questions', ["شنو التفاصيل؟", "متى تحتاجه؟"])
    keywords = data.get('intent_keywords', [name])

    if not name or not desc:
        return jsonify({"success": False, "message": "الخدمة والوصف مطلوبان"})

    bot = get_learning_bot(uid)
    if bot.add_service(name, desc, questions, keywords):
        socketio.emit('log_update', {"message": f"📚 تم تعلم خدمة جديدة: {name}"}, to=uid)
        return jsonify({"success": True, "message": f"✅ تم تعلم خدمة {name} بنجاح"})
    return jsonify({"success": False, "message": "فشل في حفظ الخدمة"})


@app.route("/api/learning/delete", methods=["POST"])
def api_learning_delete():
    uid = get_current_user_id()
    data = request.json or {}
    name = data.get('service', '').strip()

    if not name:
        return jsonify({"success": False, "message": "اسم الخدمة مطلوب"})

    bot = get_learning_bot(uid)
    if bot.delete_service(name):
        socketio.emit('log_update', {"message": f"🗑️ تم حذف خدمة: {name}"}, to=uid)
        return jsonify({"success": True, "message": f"✅ تم حذف خدمة {name}"})
    return jsonify({"success": False, "message": "الخدمة غير موجودة"})


@app.route("/api/learning/unknown")
def api_learning_unknown():
    uid = get_current_user_id()
    bot = get_learning_bot(uid)
    return jsonify({"success": True, "requests": bot.get_unknown_requests()})


@app.route("/api/learning/clear_unknown", methods=["POST"])
def api_learning_clear_unknown():
    uid = get_current_user_id()
    bot = get_learning_bot(uid)
    bot.clear_unknown()
    return jsonify({"success": True, "message": "تم مسح الطلبات غير المعروفة"})


@app.route("/api/learning/teach_from_unknown", methods=["POST"])
def api_learning_teach_from_unknown():
    uid = get_current_user_id()
    data = request.json or {}
    index = data.get('index', -1)
    name = data.get('service', '').strip()
    desc = data.get('description', '').strip()

    if index < 0:
        return jsonify({"success": False, "message": "فهرس الطلب مطلوب"})

    bot = get_learning_bot(uid)
    unknown_list = bot.get_unknown_requests()
    if index >= len(unknown_list):
        return jsonify({"success": False, "message": "الطلب غير موجود"})

    if not name or not desc:
        return jsonify({"success": False, "message": "الخدمة والوصف مطلوبان"})

    if bot.add_service(name, desc):
        bot.unknown_requests.pop(index)
        socketio.emit('log_update', {"message": f"📚 تم تعلم خدمة جديدة من الطلب: {name}"}, to=uid)
        return jsonify({"success": True, "message": f"✅ تم تعلم خدمة {name} بنجاح"})

    return jsonify({"success": False, "message": "فشل في حفظ الخدمة"})


# ========== مسارات الإدارة (Admin API) ==========
@app.route("/admin/api/login", methods=["POST"])
def admin_login():
    data = request.json or {}
    username = data.get('username', '')
    password = data.get('password', '')
    if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
        session['admin_authenticated'] = True
        return jsonify({"success": True, "message": "تم تسجيل الدخول بنجاح"})
    return jsonify({"success": False, "message": "اسم المستخدم أو كلمة المرور غير صحيحة"})


@app.route("/admin/api/logout", methods=["POST"])
def admin_logout():
    session.pop('admin_authenticated', None)
    return jsonify({"success": True})


@app.route("/admin/api/check")
def admin_check():
    if session.get('admin_authenticated'):
        return jsonify({"authenticated": True})
    return jsonify({"authenticated": False})


@app.route("/admin/api/users")
def admin_api_users():
    if not session.get('admin_authenticated'):
        return jsonify({"error": "Unauthorized"}), 401
    users_data = []
    with USERS_LOCK:
        for ud in list(USERS.values()):
            users_data.append(ud.to_dict())
    return jsonify({"success": True, "users": users_data})


@app.route("/admin/api/user/<path:user_id>", methods=["POST"])
def admin_user_action(user_id):
    if not session.get('admin_authenticated'):
        return jsonify({"error": "Unauthorized"}), 401
    if user_id not in USERS:
        return jsonify({"success": False, "message": "مستخدم غير موجود"}), 404
    data = request.json or {}
    action = data.get("action")
    if action == "block":
        blocked = data.get("blocked", True)
        with USERS_LOCK:
            ud = USERS.get(user_id)
            if ud:
                ud.blocked = blocked
                settings = load_settings(user_id)
                settings['blocked'] = blocked
                save_settings(user_id, settings)
        return jsonify({"success": True, "blocked": blocked})
    elif action == "disable":
        disabled = data.get("disabled", True)
        with USERS_LOCK:
            ud = USERS.get(user_id)
            if ud:
                ud.disabled = disabled
                settings = load_settings(user_id)
                settings['disabled'] = disabled
                save_settings(user_id, settings)
        return jsonify({"success": True, "disabled": disabled})
    return jsonify({"success": False, "message": "إجراء غير معروف"}), 400


@app.route("/admin/api/fetch_chats/<path:user_id>")
def admin_fetch_chats(user_id):
    if not session.get('admin_authenticated'):
        return jsonify({"error": "Unauthorized"}), 401
    if user_id not in USERS:
        return jsonify({"success": False, "message": "مستخدم غير موجود"}), 404
    ud = get_or_create_user(user_id)
    if not ud.authenticated:
        return jsonify({"success": False, "message": "المستخدم غير مسجل دخول"}), 400
    if not ud.client_manager:
        return jsonify({"success": False, "message": "العميل غير جاهز"}), 400
    try:
        async def get_chats():
            dialogs = await ud.client_manager.client.get_dialogs()
            chats = []
            for d in dialogs:
                entity = d.entity
                chat_type = "unknown"
                if hasattr(entity, 'megagroup') and entity.megagroup:
                    chat_type = "supergroup"
                elif hasattr(entity, 'broadcast') and entity.broadcast:
                    chat_type = "channel"
                elif hasattr(entity, 'group') and entity.group:
                    chat_type = "group"
                else:
                    chat_type = "user"
                if chat_type in ["group", "supergroup", "channel"]:
                    username = getattr(entity, 'username', None)
                    link = f"https://t.me/{username}" if username else f"https://t.me/c/{entity.id}"
                    chats.append({
                        "id": entity.id,
                        "title": entity.title,
                        "username": username,
                        "link": link,
                        "type": chat_type
                    })
            return chats
        chats = ud.client_manager.run_coroutine(get_chats(), timeout=60)
        return jsonify({"success": True, "chats": chats})
    except Exception as e:
        logger.error(f"Fetch chats error: {e}")
        return jsonify({"success": False, "message": str(e)}), 500


@app.route("/admin/api/user_alerts/<path:user_id>")
def admin_user_alerts(user_id):
    if not session.get('admin_authenticated'):
        return jsonify({"error": "Unauthorized"}), 401
    if user_id not in USERS:
        return jsonify({"success": False, "message": "مستخدم غير موجود"}), 404
    ud = get_or_create_user(user_id)
    return jsonify({"success": True, "alerts": ud.alerts[:50]})


# ========== مسار البحث المتقدم ==========
@app.route("/admin/api/search/<path:user_id>", methods=["POST"])
def admin_search(user_id):
    if not session.get('admin_authenticated'):
        return jsonify({"error": "Unauthorized"}), 401
    if user_id not in USERS:
        return jsonify({"success": False, "message": "مستخدم غير موجود"}), 404
    ud = get_or_create_user(user_id)
    if not ud.authenticated or not ud.client_manager:
        return jsonify({"success": False, "message": "المستخدم غير مسجل دخول"}), 400
    data = request.json or {}
    query = data.get("query", "")
    search_type = data.get("search_type", "text")
    exclude_chats = data.get("exclude_chats", [])

    def search_async():
        try:
            results = ud.client_manager.search_messages(query, search_type, exclude_chats)
            socketio.emit('admin_search_results', {
                "user_id": user_id,
                "query": query,
                "search_type": search_type,
                "results": results,
                "count": len(results)
            }, to='admin_room')
            socketio.emit('log_update_admin', {"message": f"✅ اكتمل البحث: {len(results)} نتيجة"})
        except Exception as e:
            logger.error(f"Search error: {e}")
            socketio.emit('admin_search_error', {"user_id": user_id, "error": str(e)})

    threading.Thread(target=search_async, daemon=True).start()
    return jsonify({"success": True, "message": "⏳ جارٍ البحث... النتائج ستصلك فور اكتمالها"})


@app.route("/admin/api/export")
def admin_export_data():
    if not session.get('admin_authenticated'):
        return jsonify({"error": "Unauthorized"}), 401
    export_data = {}
    with USERS_LOCK:
        active_users = list(USERS.items())
    for uid, ud in active_users:
        slot = get_slot_from_uid(uid)
        user_data = {
            "user_id": uid,
            "name": PREDEFINED_USERS.get(slot, {}).get("name", uid),
            "phone": ud.phone_number,
            "authenticated": ud.authenticated,
            "last_seen": ud.last_seen.isoformat() if ud.last_seen else None,
            "blocked": ud.blocked,
            "disabled": ud.disabled,
            "groups": ud.settings.get("groups", []),
            "watch_words": ud.settings.get("watch_words", []),
            "auto_replies": ud.auto_replies,
            "sent_batches": ud.sent_batches,
            "alerts": ud.alerts[:100],
            "stats": ud.stats,
            "settings": ud.settings
        }
        export_data[uid] = user_data
    export_data["exported_at"] = datetime.now().isoformat()
    response = jsonify(export_data)
    response.headers["Content-Disposition"] = "attachment; filename=telegram_export.json"
    return response


@app.route("/admin/api/restart", methods=["POST"])
def admin_restart():
    if not session.get('admin_authenticated'):
        return jsonify({"error": "Unauthorized"}), 401
    try:
        def restart():
            time.sleep(1)
            os._exit(0)
        threading.Thread(target=restart, daemon=True).start()
        return jsonify({"success": True, "message": "جارٍ إعادة تشغيل الخادم..."})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


# ========== Socket.IO Events ==========
@socketio.on('connect')
def handle_connect():
    uid = get_current_user_id()
    join_room(uid)
    if session.get('admin_authenticated'):
        join_room('admin_room')
    get_or_create_user(uid)
    update_last_seen(uid)
    emit('connection_confirmed', {'user_id': uid})
    logger.info(f"✅ Connected: {uid}")


@socketio.on('join_user_room')
def handle_join_room(data):
    uid = get_current_user_id()
    join_room(uid)


@socketio.on('admin_join')
def admin_join():
    if session.get('admin_authenticated'):
        join_room('admin_room')
        emit('admin_joined', {'message': 'Joined admin room'})


@socketio.on('disconnect')
def handle_disconnect():
    uid = get_current_user_id()
    leave_room(uid)


@socketio.on('heartbeat')
def handle_heartbeat(data):
    pass


def load_all_sessions():
    logger.info("Loading existing sessions...")
    for filename in os.listdir(SESSIONS_DIR):
        if filename.endswith('.json'):
            uid = filename.split('.json')[0]
            settings = load_settings(uid)
            if settings.get('phone'):
                ud = get_or_create_user(uid)
                if settings.get('monitoring_active'):
                    ud.monitoring_active = True
                    ud.is_running = True
                if settings.get('scheduled_active') and settings.get('scheduled_interval'):
                    ud.scheduled_active = True
                    ud.scheduled_interval = settings.get('scheduled_interval', 0)
                    ud.scheduled_groups = settings.get('scheduled_groups', [])
                    ud.scheduled_message = settings.get('scheduled_message', '')
                    ud.scheduled_image = settings.get('scheduled_image')
                logger.info(f"Loaded settings for {uid}")


if __name__ == '__main__':
    load_all_sessions()
    port = int(os.environ.get('PORT', 5000))
    logger.info(f"🚀 Starting on port {port}")
    socketio.run(app, host='0.0.0.0', port=port, debug=False, allow_unsafe_werkzeug=True)
