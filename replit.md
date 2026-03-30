# Overview

نظام إدارة حسابات تيليجرام - تطبيق ويب عربي RTL يتيح إدارة حسابات تيليجرام متعددة مع البث التلقائي للإعلانات ومراقبة الكلمات المفتاحية في الوقت الفعلي.

# User Preferences

Preferred communication style: Simple, everyday language in Arabic.

# System Architecture

## Web Framework
- **Flask** + **Flask-SocketIO** (threading mode) للتحديثات الفورية
- **Gunicorn** (gthread worker, 1 worker, 4 threads) كخادم إنتاج
- التطبيق يعمل على منفذ 5000

## Virtual Environment
- الحزم مثبتة في `.venv/` باستخدام uv pip
- مسار تشغيل: `/home/runner/workspace/.venv/bin/gunicorn`

## Telegram Integration
- **Telethon** للتواصل مع تيليجرام
- كل مستخدم له TelegramClientManager مستقل مع event loop منفصل في thread خاص
- ملفات الجلسات في مجلد `sessions/`

## User Management
- 5 مستخدمين محددين مسبقاً (user_1 حتى user_5)
- بيانات كل مستخدم معزولة في الذاكرة وملف JSON منفصل
- تبديل المستخدمين عبر واجهة الويب يحدّث session

## Key Features
- **البث التلقائي**: إرسال فوري أو مجدول بفواصل زمنية لمجموعات متعددة
- **مراقبة الكلمات المفتاحية**: تنبيهات فورية عند وجود كلمات محددة في أي رسالة
- **عرض اسم الحساب**: عند الاتصال يظهر اسم حساب تيليجرام الفعلي بدلاً من "المستخدم الأول"
- **الرد التلقائي**: ردود مؤتمتة على كلمات مفتاحية محددة
- **تعديل/حذف الرسائل**: إدارة الرسائل المرسلة دفعياً

## Real-time Communication
- Socket.IO بوضع threading وبروتوكول polling فقط
- كل مستخدم في غرفة (room) مستقلة للتحديثات المنفصلة

## Storage
- إعدادات كل مستخدم في `sessions/{user_id}.json`
- الصور المرفوعة في `static/uploads/`

## Workflow Command
```
/home/runner/workspace/.venv/bin/gunicorn --bind 0.0.0.0:5000 --reuse-port --reload --workers 1 --threads 4 main:app
```
