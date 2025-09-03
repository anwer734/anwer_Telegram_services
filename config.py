"""
إعدادات التطبيق
"""
import os
from typing import Optional
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    """إعدادات التطبيق"""
    
    # إعدادات التطبيق
    app_name: str = "مدير بوتات تيليجرام"
    debug: bool = os.getenv("DEBUG", "False").lower() == "true"
    secret_key: str = os.getenv("SESSION_SECRET", "telegram-bot-manager-secret-key-2024")
    
    # إعدادات قاعدة البيانات
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./telegram_bot.db")
    
    # إعدادات Telegram
    telegram_api_id: Optional[int] = None
    telegram_api_hash: Optional[str] = None
    
    # إعدادات السجلات
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    log_file: str = "telegram_bot.log"
    
    # إعدادات الخادم
    host: str = "0.0.0.0"
    port: int = 5000
    
    class Config:
        env_file = ".env"
        case_sensitive = False

def get_settings() -> Settings:
    """الحصول على إعدادات التطبيق"""
    return Settings()

# الحصول على الإعدادات العامة
settings = get_settings()
