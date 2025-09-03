
# استخدام Python 3.11 كصورة أساسية
FROM python:3.11-slim

# تعيين مجلد العمل
WORKDIR /app

# نسخ ملف المتطلبات أولاً للاستفادة من cache Docker
COPY requirements.txt .

# تثبيت المتطلبات
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# نسخ جميع ملفات المشروع
COPY . .

# إنشاء المجلدات المطلوبة
RUN mkdir -p anwer_users anwer_templates

# تعيين متغيرات البيئة
ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1

# فتح المنفذ
EXPOSE 4000

# تشغيل التطبيق
CMD ["python", "run.py"]
