"""
إعداد قاعدة البيانات
"""
import os
import logging
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from models import Base

logger = logging.getLogger(__name__)

# إعداد قاعدة البيانات
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./telegram_bot.db")

# إنشاء محرك قاعدة البيانات
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if "sqlite" in DATABASE_URL else {},
    echo=False  # تعيين True لعرض استعلامات SQL
)

# إنشاء SessionLocal
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def init_db():
    """تهيئة قاعدة البيانات"""
    try:
        # إنشاء الجداول
        Base.metadata.create_all(bind=engine)
        logger.info("تم إنشاء قاعدة البيانات بنجاح")
    except Exception as e:
        logger.error(f"خطأ في إنشاء قاعدة البيانات: {str(e)}")
        raise

def get_db():
    """الحصول على جلسة قاعدة البيانات"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def reset_db():
    """إعادة تعيين قاعدة البيانات"""
    try:
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        logger.info("تم إعادة تعيين قاعدة البيانات بنجاح")
    except Exception as e:
        logger.error(f"خطأ في إعادة تعيين قاعدة البيانات: {str(e)}")
        raise

class DatabaseManager:
    """مدير قاعدة البيانات"""
    
    def __init__(self):
        self.engine = engine
        self.SessionLocal = SessionLocal
    
    def get_session(self) -> Session:
        """إنشاء جلسة جديدة"""
        return self.SessionLocal()
    
    def backup_database(self, backup_path: str = None):
        """نسخ احتياطي لقاعدة البيانات"""
        if "sqlite" not in DATABASE_URL:
            logger.warning("النسخ الاحتياطي متوفر فقط لقواعد بيانات SQLite")
            return False
        
        try:
            import shutil
            from datetime import datetime
            
            if not backup_path:
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                backup_path = f"backup_telegram_bot_{timestamp}.db"
            
            source_db = DATABASE_URL.replace("sqlite:///", "")
            shutil.copy2(source_db, backup_path)
            logger.info(f"تم إنشاء نسخة احتياطية: {backup_path}")
            return True
            
        except Exception as e:
            logger.error(f"خطأ في إنشاء النسخة الاحتياطية: {str(e)}")
            return False
    
    def get_stats(self) -> dict:
        """إحصائيات قاعدة البيانات"""
        try:
            from models import User, Account, ActivityLog
            
            with self.get_session() as db:
                stats = {
                    "total_users": db.query(User).count(),
                    "total_accounts": db.query(Account).count(),
                    "active_accounts": db.query(Account).filter(Account.is_active == True).count(),
                    "total_activities": db.query(ActivityLog).count()
                }
                
                return stats
                
        except Exception as e:
            logger.error(f"خطأ في الحصول على الإحصائيات: {str(e)}")
            return {}
