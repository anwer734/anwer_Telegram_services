"""
خدمة البث التلقائي والمراقبة
"""
import asyncio
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Any
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.cron import CronTrigger

from database import SessionLocal
from models import BroadcastMessage, TelegramGroup, BroadcastLog, KeywordMonitor, MonitorAlert
from telegram_service import TelegramService

try:
    from telethon import events
except ImportError:
    events = None

logger = logging.getLogger(__name__)

class BroadcastService:
    """خدمة البث التلقائي"""
    
    def __init__(self, telegram_service: TelegramService):
        self.telegram_service = telegram_service
        self.scheduler = AsyncIOScheduler()
        self.active_broadcasts = {}
        
    async def start_scheduler(self):
        """بدء الجدولة"""
        try:
            self.scheduler.start()
            logger.info("🔄 تم بدء جدولة البث التلقائي")
            
            # تحميل الرسائل المجدولة الموجودة
            await self.load_existing_broadcasts()
            
        except Exception as e:
            logger.error(f"❌ خطأ في بدء الجدولة: {e}")
    
    async def stop_scheduler(self):
        """إيقاف الجدولة"""
        try:
            self.scheduler.shutdown()
            logger.info("⏹️ تم إيقاف جدولة البث التلقائي")
        except Exception as e:
            logger.error(f"❌ خطأ في إيقاف الجدولة: {e}")
    
    async def load_existing_broadcasts(self):
        """تحميل الرسائل المجدولة الموجودة"""
        try:
            with SessionLocal() as db:
                broadcasts = db.query(BroadcastMessage).filter(
                    BroadcastMessage.is_active == True
                ).all()
                
                for broadcast in broadcasts:
                    await self.schedule_broadcast(broadcast)
                    
                logger.info(f"📋 تم تحميل {len(broadcasts)} رسالة مجدولة")
                
        except Exception as e:
            logger.error(f"❌ خطأ في تحميل الرسائل المجدولة: {e}")
    
    async def schedule_broadcast(self, broadcast: BroadcastMessage):
        """جدولة رسالة للبث"""
        try:
            job_id = f"broadcast_{broadcast.id}"
            
            # إزالة المهمة إذا كانت موجودة
            if job_id in self.active_broadcasts:
                self.scheduler.remove_job(job_id)
            
            # تحديد نوع الجدولة
            if broadcast.schedule_type == "interval":
                trigger = IntervalTrigger(minutes=broadcast.interval_minutes)
            elif broadcast.schedule_type == "specific_time":
                trigger = DateTrigger(run_date=broadcast.specific_time)
            elif broadcast.schedule_type == "daily":
                # البحث عن الوقت من specific_time
                time_obj = broadcast.specific_time.time() if broadcast.specific_time else datetime.now().time()
                trigger = CronTrigger(hour=time_obj.hour, minute=time_obj.minute)
            else:
                logger.warning(f"⚠️ نوع جدولة غير معروف: {broadcast.schedule_type}")
                return
            
            # إضافة المهمة
            self.scheduler.add_job(
                self.execute_broadcast,
                trigger=trigger,
                args=[broadcast.id],
                id=job_id,
                replace_existing=True
            )
            
            self.active_broadcasts[job_id] = broadcast.id
            logger.info(f"⏰ تم جدولة البث: {broadcast.title}")
            
        except Exception as e:
            logger.error(f"❌ خطأ في جدولة البث: {e}")
    
    async def execute_broadcast(self, broadcast_id: int):
        """تنفيذ عملية البث"""
        try:
            with SessionLocal() as db:
                broadcast = db.query(BroadcastMessage).filter(
                    BroadcastMessage.id == broadcast_id,
                    BroadcastMessage.is_active == True
                ).first()
                
                if not broadcast:
                    logger.warning(f"⚠️ لم يتم العثور على البث: {broadcast_id}")
                    return
                
                # الحصول على المجموعات المستهدفة
                target_groups = db.query(TelegramGroup).filter(
                    TelegramGroup.id.in_(broadcast.target_groups),
                    TelegramGroup.is_active == True
                ).all()
                
                if not target_groups:
                    logger.warning(f"⚠️ لا توجد مجموعات مستهدفة للبث: {broadcast_id}")
                    return
                
                logger.info(f"📤 بدء البث: {broadcast.title} إلى {len(target_groups)} مجموعة")
                
                # إرسال الرسالة لكل مجموعة
                success_count = 0
                for group in target_groups:
                    try:
                        # محاولة الإرسال
                        success = await self.send_message_to_group(
                            broadcast.user.phone,
                            group.group_url,
                            broadcast.message_content
                        )
                        
                        # تسجيل السجل
                        log_entry = BroadcastLog(
                            broadcast_id=broadcast.id,
                            group_id=group.id,
                            success=success,
                            error_message=None if success else "فشل في الإرسال"
                        )
                        db.add(log_entry)
                        
                        if success:
                            success_count += 1
                            group.last_message_sent = datetime.utcnow()
                        
                        # فاصل زمني بين الرسائل لتجنب الحظر
                        await asyncio.sleep(2)
                        
                    except Exception as e:
                        logger.error(f"❌ خطأ في إرسال رسالة للمجموعة {group.name}: {e}")
                        
                        # تسجيل الخطأ
                        log_entry = BroadcastLog(
                            broadcast_id=broadcast.id,
                            group_id=group.id,
                            success=False,
                            error_message=str(e)
                        )
                        db.add(log_entry)
                
                # تحديث آخر إرسال
                broadcast.last_sent = datetime.utcnow()
                db.commit()
                
                logger.info(f"✅ تم إنهاء البث: {success_count}/{len(target_groups)} رسالة نجحت")
                
        except Exception as e:
            logger.error(f"❌ خطأ في تنفيذ البث: {e}")
    
    async def send_message_to_group(self, user_phone: str, group_url: str, message: str) -> bool:
        """إرسال رسالة لمجموعة محددة"""
        try:
            # التحقق من اتصال المستخدم
            if not self.telegram_service.is_connected(user_phone):
                logger.warning(f"⚠️ المستخدم {user_phone} غير متصل")
                return False
            
            # إرسال الرسالة
            success = await self.telegram_service.send_message(user_phone, group_url, message)
            
            if success:
                logger.info(f"✅ تم إرسال رسالة إلى {group_url}")
            else:
                logger.warning(f"⚠️ فشل إرسال رسالة إلى {group_url}")
            
            return success
            
        except Exception as e:
            logger.error(f"❌ خطأ في إرسال رسالة: {e}")
            return False
    
    async def add_broadcast(self, broadcast_data: Dict[str, Any]) -> bool:
        """إضافة بث جديد"""
        try:
            with SessionLocal() as db:
                # إنشاء رسالة البث
                broadcast = BroadcastMessage(
                    user_id=broadcast_data['user_id'],
                    title=broadcast_data['title'],
                    message_content=broadcast_data['message_content'],
                    target_groups=broadcast_data['target_groups'],
                    schedule_type=broadcast_data['schedule_type'],
                    interval_minutes=broadcast_data.get('interval_minutes'),
                    specific_time=broadcast_data.get('specific_time'),
                    is_active=True
                )
                
                db.add(broadcast)
                db.commit()
                db.refresh(broadcast)
                
                # جدولة البث
                await self.schedule_broadcast(broadcast)
                
                logger.info(f"✅ تم إضافة بث جديد: {broadcast.title}")
                return True
                
        except Exception as e:
            logger.error(f"❌ خطأ في إضافة البث: {e}")
            return False
    
    async def stop_broadcast(self, broadcast_id: int) -> bool:
        """إيقاف بث"""
        try:
            job_id = f"broadcast_{broadcast_id}"
            
            if job_id in self.active_broadcasts:
                self.scheduler.remove_job(job_id)
                del self.active_broadcasts[job_id]
            
            # تحديث قاعدة البيانات
            with SessionLocal() as db:
                broadcast = db.query(BroadcastMessage).filter(
                    BroadcastMessage.id == broadcast_id
                ).first()
                
                if broadcast:
                    broadcast.is_active = False
                    db.commit()
            
            logger.info(f"⏹️ تم إيقاف البث: {broadcast_id}")
            return True
            
        except Exception as e:
            logger.error(f"❌ خطأ في إيقاف البث: {e}")
            return False


class KeywordMonitorService:
    """خدمة مراقبة الكلمات المفتاحية"""
    
    def __init__(self, telegram_service: TelegramService):
        self.telegram_service = telegram_service
        self.monitoring_tasks = {}
        self.active_monitors = {}
    
    async def start_monitoring(self, user_phone: str, user_id: int):
        """بدء مراقبة الكلمات المفتاحية"""
        try:
            if not self.telegram_service.is_connected(user_phone):
                logger.warning(f"⚠️ المستخدم {user_phone} غير متصل")
                return False
            
            # الحصول على الكلمات المفتاحية
            with SessionLocal() as db:
                keywords = db.query(KeywordMonitor).filter(
                    KeywordMonitor.user_id == user_id,
                    KeywordMonitor.is_active == True
                ).all()
            
            if not keywords:
                logger.info(f"📝 لا توجد كلمات مفتاحية للمراقبة للمستخدم: {user_id}")
                return True
            
            # بدء مهمة المراقبة
            task_key = f"{user_phone}_{user_id}"
            if task_key in self.monitoring_tasks:
                self.monitoring_tasks[task_key].cancel()
            
            self.monitoring_tasks[task_key] = asyncio.create_task(
                self._monitor_messages(user_phone, user_id, keywords)
            )
            
            logger.info(f"👁️ بدء مراقبة {len(keywords)} كلمة مفتاحية للمستخدم: {user_id}")
            return True
            
        except Exception as e:
            logger.error(f"❌ خطأ في بدء المراقبة: {e}")
            return False
    
    async def stop_monitoring(self, user_phone: str, user_id: int):
        """إيقاف مراقبة الكلمات المفتاحية"""
        try:
            task_key = f"{user_phone}_{user_id}"
            
            if task_key in self.monitoring_tasks:
                self.monitoring_tasks[task_key].cancel()
                del self.monitoring_tasks[task_key]
            
            logger.info(f"⏹️ تم إيقاف المراقبة للمستخدم: {user_id}")
            return True
            
        except Exception as e:
            logger.error(f"❌ خطأ في إيقاف المراقبة: {e}")
            return False
    
    async def _monitor_messages(self, user_phone: str, user_id: int, keywords: List[KeywordMonitor]):
        """مراقبة الرسائل للكلمات المفتاحية"""
        try:
            client = self.telegram_service.clients.get(user_phone)
            if not client:
                logger.warning(f"⚠️ لم يتم العثور على عميل للمستخدم: {user_phone}")
                return
            
            keyword_list = [kw.keyword.lower() for kw in keywords if not kw.case_sensitive] + \
                          [kw.keyword for kw in keywords if kw.case_sensitive]
            
            @client.on(events.NewMessage)
            async def message_handler(event):
                try:
                    message_text = event.message.message or ""
                    
                    # البحث عن الكلمات المفتاحية
                    for keyword in keywords:
                        search_text = message_text.lower() if not keyword.case_sensitive else message_text
                        search_keyword = keyword.keyword.lower() if not keyword.case_sensitive else keyword.keyword
                        
                        if search_keyword in search_text:
                            await self._create_alert(event, keyword, user_id)
                            break
                    
                except Exception as e:
                    logger.error(f"❌ خطأ في معالجة الرسالة: {e}")
            
            # الحفاظ على المراقبة نشطة
            while True:
                await asyncio.sleep(60)  # فحص كل دقيقة
                
        except Exception as e:
            logger.error(f"❌ خطأ في مراقبة الرسائل: {e}")
    
    async def _create_alert(self, event, keyword: KeywordMonitor, user_id: int):
        """إنشاء تنبيه عند العثور على كلمة مفتاحية"""
        try:
            # الحصول على معلومات المرسل
            sender = await event.get_sender()
            sender_name = getattr(sender, 'first_name', 'مجهول')
            sender_username = getattr(sender, 'username', None)
            
            # الحصول على معلومات المجموعة
            chat = await event.get_chat()
            group_name = getattr(chat, 'title', 'محادثة خاصة')
            
            # إنشاء التنبيه
            with SessionLocal() as db:
                alert = MonitorAlert(
                    user_id=user_id,
                    keyword_id=keyword.id,
                    group_name=group_name,
                    sender_name=sender_name,
                    sender_username=sender_username,
                    message_content=event.message.message,
                    detected_at=datetime.utcnow()
                )
                
                db.add(alert)
                db.commit()
            
            logger.info(f"🚨 تم إنشاء تنبيه للكلمة: {keyword.keyword} في المجموعة: {group_name}")
            
        except Exception as e:
            logger.error(f"❌ خطأ في إنشاء التنبيه: {e}")
    
    async def add_keyword(self, user_id: int, keyword: str, case_sensitive: bool = False) -> bool:
        """إضافة كلمة مفتاحية جديدة"""
        try:
            with SessionLocal() as db:
                monitor = KeywordMonitor(
                    user_id=user_id,
                    keyword=keyword,
                    case_sensitive=case_sensitive,
                    is_active=True
                )
                
                db.add(monitor)
                db.commit()
            
            logger.info(f"✅ تم إضافة كلمة مفتاحية جديدة: {keyword}")
            return True
            
        except Exception as e:
            logger.error(f"❌ خطأ في إضافة الكلمة المفتاحية: {e}")
            return False
    
    async def remove_keyword(self, keyword_id: int) -> bool:
        """إزالة كلمة مفتاحية"""
        try:
            with SessionLocal() as db:
                keyword = db.query(KeywordMonitor).filter(
                    KeywordMonitor.id == keyword_id
                ).first()
                
                if keyword:
                    keyword.is_active = False
                    db.commit()
                    
                    logger.info(f"🗑️ تم إزالة الكلمة المفتاحية: {keyword.keyword}")
                    return True
            
            return False
            
        except Exception as e:
            logger.error(f"❌ خطأ في إزالة الكلمة المفتاحية: {e}")
            return False


# إنشاء خدمات البث والمراقبة
broadcast_service = None
keyword_monitor_service = None

def initialize_services(telegram_service: TelegramService):
    """تهيئة الخدمات"""
    global broadcast_service, keyword_monitor_service
    
    broadcast_service = BroadcastService(telegram_service)
    keyword_monitor_service = KeywordMonitorService(telegram_service)
    
    return broadcast_service, keyword_monitor_service