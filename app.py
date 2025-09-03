"""
التطبيق الرئيسي لإدارة بوتات Telegram
"""
import os
import logging
from typing import Optional
from pathlib import Path

from fastapi import FastAPI, Request, Form, Depends, HTTPException, status
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from starlette.middleware.sessions import SessionMiddleware

from database import init_db, get_db
from models import User, Account, ActivityLog, TelegramGroup, BroadcastMessage, KeywordMonitor, MonitorAlert
from telegram_service import TelegramService
from config import get_settings
from broadcast_service import initialize_services
import asyncio
from datetime import datetime, timedelta

# إعداد السجلات
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('telegram_bot.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# إنشاء التطبيق
app = FastAPI(
    title="مدير بوتات تيليجرام",
    description="تطبيق ويب لإدارة ومراقبة بوتات Telegram",
    version="1.0.0"
)

# إعداد الجلسات
app.add_middleware(
    SessionMiddleware, 
    secret_key=os.getenv("SESSION_SECRET", "telegram-bot-manager-secret-key-2024")
)

# إعداد الملفات الثابتة والقوالب
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

# إعداد قاعدة البيانات
init_db()

# خدمة Telegram
telegram_service = TelegramService()

# تهيئة خدمات البث والمراقبة
broadcast_service, keyword_monitor_service = initialize_services(telegram_service)

# نظام الأمان البسيط
security = HTTPBearer(auto_error=False)

def get_current_user(request: Request) -> Optional[dict]:
    """الحصول على المستخدم الحالي من الجلسة"""
    return request.session.get("user")

def require_auth(request: Request):
    """التحقق من تسجيل الدخول"""
    user = get_current_user(request)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="يجب تسجيل الدخول أولاً"
        )
    return user

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """الصفحة الرئيسية"""
    user = get_current_user(request)
    if user:
        return RedirectResponse(url="/dashboard", status_code=302)
    
    return templates.TemplateResponse(
        "index.html",
        {"request": request, "title": "مدير بوتات تيليجرام"}
    )

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    """صفحة تسجيل الدخول"""
    user = get_current_user(request)
    if user:
        return RedirectResponse(url="/dashboard", status_code=302)
    
    return templates.TemplateResponse(
        "login.html",
        {"request": request, "title": "تسجيل الدخول"}
    )

@app.post("/login")
async def login(
    request: Request,
    phone: str = Form(...),
    api_id: str = Form(...),
    api_hash: str = Form(...),
    db=Depends(get_db)
):
    """معالج تسجيل الدخول"""
    try:
        # التحقق من البيانات
        if not phone or not api_id or not api_hash:
            return templates.TemplateResponse(
                "login.html",
                {
                    "request": request,
                    "error": "جميع الحقول مطلوبة",
                    "title": "تسجيل الدخول"
                }
            )
        
        # البحث عن المستخدم أو إنشاؤه
        user = db.query(User).filter(User.phone == phone).first()
        if not user:
            user = User(
                phone=phone,
                api_id=int(api_id),
                api_hash=api_hash,
                created_at=datetime.utcnow()
            )
            db.add(user)
            db.commit()
            db.refresh(user)
        
        # حفظ بيانات المستخدم في الجلسة
        request.session["user"] = {
            "id": user.id,
            "phone": user.phone,
            "api_id": user.api_id,
            "api_hash": user.api_hash
        }
        
        # تسجيل النشاط
        activity = ActivityLog(
            user_id=user.id,
            action="login",
            details=f"تسجيل دخول من رقم {phone}",
            timestamp=datetime.utcnow()
        )
        db.add(activity)
        db.commit()
        
        logger.info(f"تم تسجيل دخول المستخدم: {phone}")
        return RedirectResponse(url="/dashboard", status_code=302)
        
    except Exception as e:
        logger.error(f"خطأ في تسجيل الدخول: {str(e)}")
        return templates.TemplateResponse(
            "login.html",
            {
                "request": request,
                "error": f"خطأ في تسجيل الدخول: {str(e)}",
                "title": "تسجيل الدخول"
            }
        )

@app.get("/logout")
async def logout(request: Request):
    """تسجيل الخروج"""
    request.session.clear()
    return RedirectResponse(url="/", status_code=302)

@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request, user=Depends(require_auth), db=Depends(get_db)):
    """لوحة التحكم الرئيسية"""
    try:
        # إحصائيات سريعة
        total_accounts = db.query(Account).filter(Account.user_id == user["id"]).count()
        active_accounts = db.query(Account).filter(
            Account.user_id == user["id"],
            Account.is_active == True
        ).count()
        
        # آخر الأنشطة
        recent_activities = db.query(ActivityLog).filter(
            ActivityLog.user_id == user["id"]
        ).order_by(ActivityLog.timestamp.desc()).limit(10).all()
        
        return templates.TemplateResponse(
            "dashboard.html",
            {
                "request": request,
                "user": user,
                "total_accounts": total_accounts,
                "active_accounts": active_accounts,
                "recent_activities": recent_activities,
                "title": "لوحة التحكم"
            }
        )
    except Exception as e:
        logger.error(f"خطأ في لوحة التحكم: {str(e)}")
        return templates.TemplateResponse(
            "dashboard.html",
            {
                "request": request,
                "user": user,
                "error": f"خطأ في تحميل البيانات: {str(e)}",
                "title": "لوحة التحكم"
            }
        )

@app.get("/accounts", response_class=HTMLResponse)
async def accounts_page(request: Request, user=Depends(require_auth), db=Depends(get_db)):
    """صفحة إدارة الحسابات"""
    try:
        accounts = db.query(Account).filter(Account.user_id == user["id"]).all()
        
        return templates.TemplateResponse(
            "accounts.html",
            {
                "request": request,
                "user": user,
                "accounts": accounts,
                "title": "إدارة الحسابات"
            }
        )
    except Exception as e:
        logger.error(f"خطأ في صفحة الحسابات: {str(e)}")
        return templates.TemplateResponse(
            "accounts.html",
            {
                "request": request,
                "user": user,
                "error": f"خطأ في تحميل الحسابات: {str(e)}",
                "title": "إدارة الحسابات"
            }
        )

@app.post("/accounts/add")
async def add_account(
    request: Request,
    account_name: str = Form(...),
    session_string: str = Form(None),
    user=Depends(require_auth),
    db=Depends(get_db)
):
    """إضافة حساب جديد"""
    try:
        # إنشاء حساب جديد
        new_account = Account(
            user_id=user["id"],
            name=account_name,
            session_string=session_string or "",
            is_active=False,
            created_at=datetime.utcnow()
        )
        
        db.add(new_account)
        db.commit()
        db.refresh(new_account)
        
        # تسجيل النشاط
        activity = ActivityLog(
            user_id=user["id"],
            action="add_account",
            details=f"إضافة حساب جديد: {account_name}",
            timestamp=datetime.utcnow()
        )
        db.add(activity)
        db.commit()
        
        logger.info(f"تم إضافة حساب جديد: {account_name} للمستخدم {user['phone']}")
        return RedirectResponse(url="/accounts", status_code=302)
        
    except Exception as e:
        logger.error(f"خطأ في إضافة الحساب: {str(e)}")
        return RedirectResponse(url="/accounts?error=add_failed", status_code=302)

@app.post("/accounts/{account_id}/connect")
async def connect_account(
    account_id: int,
    request: Request,
    user=Depends(require_auth),
    db=Depends(get_db)
):
    """الاتصال بحساب Telegram"""
    try:
        account = db.query(Account).filter(
            Account.id == account_id,
            Account.user_id == user["id"]
        ).first()
        
        if not account:
            raise HTTPException(status_code=404, detail="الحساب غير موجود")
        
        # محاولة الاتصال باستخدام Telethon
        success = await telegram_service.connect_account(
            user["api_id"],
            user["api_hash"],
            user["phone"],
            account.session_string
        )
        
        if success:
            account.is_active = True
            account.last_activity = datetime.utcnow()
            
            # تسجيل النشاط
            activity = ActivityLog(
                user_id=user["id"],
                action="connect_account",
                details=f"تم الاتصال بالحساب: {account.name}",
                timestamp=datetime.utcnow()
            )
            db.add(activity)
            
        db.commit()
        
        return {"success": success, "message": "تم الاتصال بنجاح" if success else "فشل في الاتصال"}
        
    except Exception as e:
        logger.error(f"خطأ في الاتصال بالحساب: {str(e)}")
        return {"success": False, "message": f"خطأ: {str(e)}"}

@app.get("/logs", response_class=HTMLResponse)
async def logs_page(request: Request, user=Depends(require_auth), db=Depends(get_db)):
    """صفحة السجلات"""
    try:
        logs = db.query(ActivityLog).filter(
            ActivityLog.user_id == user["id"]
        ).order_by(ActivityLog.timestamp.desc()).limit(100).all()
        
        return templates.TemplateResponse(
            "logs.html",
            {
                "request": request,
                "user": user,
                "logs": logs,
                "title": "السجلات"
            }
        )
    except Exception as e:
        logger.error(f"خطأ في صفحة السجلات: {str(e)}")
        return templates.TemplateResponse(
            "logs.html",
            {
                "request": request,
                "user": user,
                "error": f"خطأ في تحميل السجلات: {str(e)}",
                "title": "السجلات"
            }
        )

@app.get("/api/status")
async def get_status(user=Depends(require_auth), db=Depends(get_db)):
    """API للحصول على حالة الحسابات"""
    try:
        accounts = db.query(Account).filter(Account.user_id == user["id"]).all()
        
        status_data = {
            "total_accounts": len(accounts),
            "active_accounts": len([a for a in accounts if a.is_active]),
            "accounts": [
                {
                    "id": account.id,
                    "name": account.name,
                    "is_active": account.is_active,
                    "last_activity": account.last_activity.isoformat() if account.last_activity else None
                }
                for account in accounts
            ]
        }
        
        return status_data
        
    except Exception as e:
        logger.error(f"خطأ في API الحالة: {str(e)}")
        return {"error": str(e)}

# معالج الأخطاء
@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    return templates.TemplateResponse(
        "base.html",
        {
            "request": request,
            "title": "الصفحة غير موجودة",
            "error": "الصفحة المطلوبة غير موجودة"
        },
        status_code=404
    )

@app.exception_handler(500)
async def internal_error_handler(request: Request, exc):
    logger.error(f"خطأ داخلي في الخادم: {str(exc)}")
    return templates.TemplateResponse(
        "base.html",
        {
            "request": request,
            "title": "خطأ في الخادم",
            "error": "حدث خطأ داخلي في الخادم"
        },
        status_code=500
    )

# مسارات إدارة المجموعات
@app.get("/groups", response_class=HTMLResponse)
async def groups_page(request: Request, user=Depends(require_auth), db=Depends(get_db)):
    """صفحة إدارة المجموعات"""
    try:
        groups = db.query(TelegramGroup).filter(TelegramGroup.user_id == user["id"]).all()
        active_groups = len([g for g in groups if g.is_active])
        
        return templates.TemplateResponse(
            "groups.html",
            {
                "request": request,
                "user": user,
                "groups": groups,
                "active_groups": active_groups,
                "broadcast_count": 0,
                "total_sent": 0,
                "title": "إدارة المجموعات"
            }
        )
    except Exception as e:
        logger.error(f"خطأ في صفحة المجموعات: {str(e)}")
        return templates.TemplateResponse(
            "groups.html",
            {
                "request": request,
                "user": user,
                "groups": [],
                "error": f"خطأ في تحميل المجموعات: {str(e)}",
                "title": "إدارة المجموعات"
            }
        )

@app.post("/groups/add")
async def add_group(
    request: Request,
    group_name: str = Form(...),
    group_url: str = Form(...),
    user=Depends(require_auth),
    db=Depends(get_db)
):
    """إضافة مجموعة جديدة"""
    try:
        new_group = TelegramGroup(
            user_id=user["id"],
            name=group_name,
            group_url=group_url,
            is_active=True,
            created_at=datetime.utcnow()
        )
        
        db.add(new_group)
        db.commit()
        db.refresh(new_group)
        
        activity = ActivityLog(
            user_id=user["id"],
            action="add_group",
            details=f"إضافة مجموعة: {group_name}",
            timestamp=datetime.utcnow()
        )
        db.add(activity)
        db.commit()
        
        logger.info(f"تم إضافة مجموعة جديدة: {group_name}")
        return RedirectResponse(url="/groups", status_code=302)
        
    except Exception as e:
        logger.error(f"خطأ في إضافة المجموعة: {str(e)}")
        return RedirectResponse(url="/groups?error=add_failed", status_code=302)

# مسارات البث التلقائي
@app.get("/broadcast", response_class=HTMLResponse)
async def broadcast_page(request: Request, user=Depends(require_auth), db=Depends(get_db)):
    """صفحة البث التلقائي"""
    try:
        broadcasts = db.query(BroadcastMessage).filter(
            BroadcastMessage.user_id == user["id"]
        ).order_by(BroadcastMessage.created_at.desc()).all()
        
        groups = db.query(TelegramGroup).filter(
            TelegramGroup.user_id == user["id"],
            TelegramGroup.is_active == True
        ).all()
        
        active_broadcasts = len([b for b in broadcasts if b.is_active])
        
        return templates.TemplateResponse(
            "broadcast.html",
            {
                "request": request,
                "user": user,
                "broadcasts": broadcasts,
                "groups": groups,
                "active_broadcasts": active_broadcasts,
                "total_sent_today": 0,
                "scheduled_broadcasts": len(broadcasts),
                "success_rate": 100,
                "title": "البث التلقائي"
            }
        )
    except Exception as e:
        logger.error(f"خطأ في صفحة البث: {str(e)}")
        return templates.TemplateResponse(
            "broadcast.html",
            {
                "request": request,
                "user": user,
                "broadcasts": [],
                "groups": [],
                "error": f"خطأ في تحميل بيانات البث: {str(e)}",
                "title": "البث التلقائي"
            }
        )

# مسارات مراقبة الكلمات المفتاحية
@app.get("/monitoring", response_class=HTMLResponse)
async def monitoring_page(request: Request, user=Depends(require_auth), db=Depends(get_db)):
    """صفحة مراقبة الكلمات المفتاحية"""
    try:
        keywords = db.query(KeywordMonitor).filter(
            KeywordMonitor.user_id == user["id"]
        ).order_by(KeywordMonitor.created_at.desc()).all()
        
        alerts = db.query(MonitorAlert).filter(
            MonitorAlert.user_id == user["id"]
        ).order_by(MonitorAlert.detected_at.desc()).limit(50).all()
        
        active_keywords = len([k for k in keywords if k.is_active])
        unread_alerts = len([a for a in alerts if not a.is_read])
        alerts_today = len([a for a in alerts if a.detected_at.date() == datetime.utcnow().date()])
        
        return templates.TemplateResponse(
            "monitoring.html",
            {
                "request": request,
                "user": user,
                "keywords": keywords,
                "alerts": alerts,
                "active_keywords": active_keywords,
                "unread_alerts": unread_alerts,
                "alerts_today": alerts_today,
                "monitoring_groups": 0,
                "title": "مراقبة الكلمات المفتاحية"
            }
        )
    except Exception as e:
        logger.error(f"خطأ في صفحة المراقبة: {str(e)}")
        return templates.TemplateResponse(
            "monitoring.html",
            {
                "request": request,
                "user": user,
                "keywords": [],
                "alerts": [],
                "error": f"خطأ في تحميل بيانات المراقبة: {str(e)}",
                "title": "مراقبة الكلمات المفتاحية"
            }
        )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=5000)
