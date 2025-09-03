"""
خدمة Telegram باستخدام Telethon
"""
import logging
import asyncio
from typing import Optional, Dict, Any
from pathlib import Path
import os

try:
    from telethon import TelegramClient
    from telethon.errors import PhoneCodeInvalidError, PhoneNumberInvalidError, SessionPasswordNeededError
except ImportError:
    logging.warning("Telethon غير مثبت. سيتم تعطيل وظائف Telegram.")
    TelegramClient = None
    PhoneNumberInvalidError = Exception

logger = logging.getLogger(__name__)

class TelegramService:
    """خدمة إدارة اتصالات Telegram"""
    
    def __init__(self):
        self.clients: Dict[str, Any] = {}
        self.sessions_dir = Path("sessions")
        self.sessions_dir.mkdir(exist_ok=True)
    
    async def connect_account(
        self, 
        api_id: int, 
        api_hash: str, 
        phone: str, 
        session_string: Optional[str] = None
    ) -> bool:
        """
        الاتصال بحساب Telegram
        """
        if not TelegramClient:
            logger.error("Telethon غير متوفر")
            return False
        
        try:
            # إنشاء مجلد الجلسات إذا لم يكن موجوداً
            session_path = self.sessions_dir / f"{phone}.session"
            
            # إنشاء عميل Telegram
            client = TelegramClient(
                str(session_path),
                api_id,
                api_hash
            )
            
            # محاولة الاتصال
            await client.connect()
            
            # التحقق من تسجيل الدخول
            if not await client.is_user_authorized():
                logger.info(f"إرسال رمز التحقق لـ {phone}")
                await client.send_code_request(phone)
                # في التطبيق الحقيقي، ستحتاج لإدخال الرمز من المستخدم
                logger.warning("يحتاج المستخدم لإدخال رمز التحقق")
                return False
            
            # الحصول على معلومات المستخدم
            me = await client.get_me()
            logger.info(f"تم الاتصال بنجاح بحساب: {getattr(me, 'first_name', 'Unknown')} ({getattr(me, 'phone', phone)})")
            
            # حفظ العميل
            self.clients[phone] = client
            
            return True
            
        except PhoneNumberInvalidError:
            logger.error(f"رقم هاتف غير صحيح: {phone}")
            return False
        except Exception as e:
            logger.error(f"خطأ في الاتصال بـ {phone}: {str(e)}")
            return False
    
    async def disconnect_account(self, phone: str) -> bool:
        """
        قطع الاتصال بحساب
        """
        try:
            if phone in self.clients:
                client = self.clients[phone]
                await client.disconnect()
                del self.clients[phone]
                logger.info(f"تم قطع الاتصال بحساب: {phone}")
                return True
            return False
        except Exception as e:
            logger.error(f"خطأ في قطع الاتصال: {str(e)}")
            return False
    
    async def get_account_info(self, phone: str) -> Optional[Dict[str, Any]]:
        """
        الحصول على معلومات الحساب
        """
        try:
            if phone not in self.clients:
                return None
            
            client = self.clients[phone]
            me = await client.get_me()
            
            return {
                "id": me.id,
                "first_name": me.first_name,
                "last_name": me.last_name,
                "username": me.username,
                "phone": me.phone,
                "is_verified": me.verified,
                "is_premium": me.premium
            }
        except Exception as e:
            logger.error(f"خطأ في الحصول على معلومات الحساب: {str(e)}")
            return None
    
    async def send_message(self, phone: str, target: str, message: str) -> bool:
        """
        إرسال رسالة
        """
        try:
            if phone not in self.clients:
                logger.error(f"الحساب {phone} غير متصل")
                return False
            
            client = self.clients[phone]
            await client.send_message(target, message)
            logger.info(f"تم إرسال رسالة من {phone} إلى {target}")
            return True
            
        except Exception as e:
            logger.error(f"خطأ في إرسال الرسالة: {str(e)}")
            return False
    
    async def get_dialogs(self, phone: str, limit: int = 10) -> list:
        """
        الحصول على قائمة المحادثات
        """
        try:
            if phone not in self.clients:
                return []
            
            client = self.clients[phone]
            dialogs = []
            
            async for dialog in client.iter_dialogs(limit=limit):
                dialogs.append({
                    "id": dialog.id,
                    "name": dialog.name,
                    "is_user": dialog.is_user,
                    "is_group": dialog.is_group,
                    "is_channel": dialog.is_channel,
                    "unread_count": dialog.unread_count
                })
            
            return dialogs
            
        except Exception as e:
            logger.error(f"خطأ في الحصول على المحادثات: {str(e)}")
            return []
    
    def is_connected(self, phone: str) -> bool:
        """
        التحقق من حالة الاتصال
        """
        return phone in self.clients
    
    async def cleanup(self):
        """
        تنظيف الاتصالات
        """
        for phone, client in self.clients.items():
            try:
                await client.disconnect()
                logger.info(f"تم قطع الاتصال بـ {phone}")
            except Exception as e:
                logger.error(f"خطأ في تنظيف الاتصال لـ {phone}: {str(e)}")
        
        self.clients.clear()
