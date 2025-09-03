"""
نماذج قاعدة البيانات
"""
from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text, ForeignKey, JSON, Float
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from datetime import datetime

Base = declarative_base()

class User(Base):
    """نموذج المستخدم"""
    __tablename__ = "users"
    
    id = Column(Integer, primary_key=True, index=True)
    phone = Column(String(20), unique=True, index=True, nullable=False)
    api_id = Column(Integer, nullable=False)
    api_hash = Column(String(100), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # العلاقات
    accounts = relationship("Account", back_populates="user", cascade="all, delete-orphan")
    activity_logs = relationship("ActivityLog", back_populates="user", cascade="all, delete-orphan")
    telegram_groups = relationship("TelegramGroup", cascade="all, delete-orphan")
    broadcast_messages = relationship("BroadcastMessage", cascade="all, delete-orphan")
    keyword_monitors = relationship("KeywordMonitor", cascade="all, delete-orphan")
    monitor_alerts = relationship("MonitorAlert", cascade="all, delete-orphan")

class Account(Base):
    """نموذج الحساب"""
    __tablename__ = "accounts"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String(100), nullable=False)
    session_string = Column(Text, nullable=True)
    is_active = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_activity = Column(DateTime, nullable=True)
    
    # العلاقات
    user = relationship("User", back_populates="accounts")

class ActivityLog(Base):
    """نموذج سجل الأنشطة"""
    __tablename__ = "activity_logs"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    action = Column(String(100), nullable=False)
    details = Column(Text, nullable=True)
    timestamp = Column(DateTime, default=datetime.utcnow)
    
    # العلاقات
    user = relationship("User", back_populates="activity_logs")

class TelegramGroup(Base):
    """نموذج مجموعات تيليجرام"""
    __tablename__ = "telegram_groups"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String(200), nullable=False)
    group_url = Column(String(500), nullable=False)
    group_id = Column(String(100), nullable=True)  # معرف المجموعة في تيليجرام
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_message_sent = Column(DateTime, nullable=True)
    
    # العلاقات
    user = relationship("User")

class BroadcastMessage(Base):
    """نموذج رسائل البث"""
    __tablename__ = "broadcast_messages"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    title = Column(String(200), nullable=False)
    message_content = Column(Text, nullable=False)
    target_groups = Column(JSON, nullable=False)  # قائمة معرفات المجموعات
    schedule_type = Column(String(50), nullable=False)  # interval, specific_time, daily
    interval_minutes = Column(Integer, nullable=True)  # للإرسال كل فترة
    specific_time = Column(DateTime, nullable=True)  # للإرسال في وقت محدد
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_sent = Column(DateTime, nullable=True)
    
    # العلاقات
    user = relationship("User")

class KeywordMonitor(Base):
    """نموذج مراقبة الكلمات المفتاحية"""
    __tablename__ = "keyword_monitors"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    keyword = Column(String(200), nullable=False)
    is_active = Column(Boolean, default=True)
    case_sensitive = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # العلاقات
    user = relationship("User")

class MonitorAlert(Base):
    """نموذج تنبيهات المراقبة"""
    __tablename__ = "monitor_alerts"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    keyword_id = Column(Integer, ForeignKey("keyword_monitors.id"), nullable=False)
    group_name = Column(String(200), nullable=False)
    group_url = Column(String(500), nullable=True)
    sender_name = Column(String(200), nullable=True)
    sender_username = Column(String(100), nullable=True)
    message_content = Column(Text, nullable=False)
    message_url = Column(String(500), nullable=True)
    detected_at = Column(DateTime, default=datetime.utcnow)
    is_read = Column(Boolean, default=False)
    
    # العلاقات
    user = relationship("User")
    keyword = relationship("KeywordMonitor")

class BroadcastLog(Base):
    """نموذج سجل الإرسال"""
    __tablename__ = "broadcast_logs"
    
    id = Column(Integer, primary_key=True, index=True)
    broadcast_id = Column(Integer, ForeignKey("broadcast_messages.id"), nullable=False)
    group_id = Column(Integer, ForeignKey("telegram_groups.id"), nullable=False)
    sent_at = Column(DateTime, default=datetime.utcnow)
    success = Column(Boolean, default=False)
    error_message = Column(Text, nullable=True)
    
    # العلاقات
    broadcast = relationship("BroadcastMessage")
    group = relationship("TelegramGroup")
