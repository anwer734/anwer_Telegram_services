/**
 * ملف JavaScript الرئيسي لتطبيق إدارة بوتات تيليجرام
 */

// إعدادات عامة
const CONFIG = {
    APP_NAME: 'مدير بوتات تيليجرام',
    API_BASE_URL: '',
    REFRESH_INTERVAL: 30000, // 30 ثانية
    NOTIFICATION_TIMEOUT: 5000 // 5 ثوان
};

// متغيرات عامة
let refreshInterval;
let notificationToasts = [];

/**
 * تهيئة التطبيق عند تحميل الصفحة
 */
document.addEventListener('DOMContentLoaded', function() {
    initializeApp();
    setupEventListeners();
    startAutoRefresh();
});

/**
 * تهيئة التطبيق
 */
function initializeApp() {
    console.log('🚀 تم تحميل تطبيق مدير بوتات تيليجرام');
    
    // تهيئة Bootstrap tooltips
    initializeTooltips();
    
    // تهيئة المودالز
    initializeModals();
    
    // تهيئة النماذج
    initializeForms();
    
    // تحديث الوقت النسبي
    updateRelativeTimes();
    setInterval(updateRelativeTimes, 60000); // كل دقيقة
}

/**
 * إعداد مستمعي الأحداث
 */
function setupEventListeners() {
    // زر التحديث العام
    const refreshButtons = document.querySelectorAll('[data-action="refresh"]');
    refreshButtons.forEach(btn => {
        btn.addEventListener('click', handleRefresh);
    });
    
    // أزرار الاتصال/قطع الاتصال
    const connectionButtons = document.querySelectorAll('[data-action="toggle-connection"]');
    connectionButtons.forEach(btn => {
        btn.addEventListener('click', handleConnectionToggle);
    });
    
    // مراقبة تغييرات النماذج
    const forms = document.querySelectorAll('form');
    forms.forEach(form => {
        form.addEventListener('submit', handleFormSubmit);
    });
    
    // مراقبة النقر على الروابط الخارجية
    const externalLinks = document.querySelectorAll('a[target="_blank"]');
    externalLinks.forEach(link => {
        link.addEventListener('click', function() {
            showNotification('تم فتح الرابط في نافذة جديدة', 'info');
        });
    });
}

/**
 * بدء التحديث التلقائي
 */
function startAutoRefresh() {
    // تحديث البيانات كل 30 ثانية في صفحة لوحة التحكم
    if (window.location.pathname === '/dashboard') {
        refreshInterval = setInterval(() => {
            updateDashboardData();
        }, CONFIG.REFRESH_INTERVAL);
    }
}

/**
 * تهيئة Bootstrap tooltips
 */
function initializeTooltips() {
    const tooltipTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="tooltip"]'));
    tooltipTriggerList.map(function(tooltipTriggerEl) {
        return new bootstrap.Tooltip(tooltipTriggerEl);
    });
}

/**
 * تهيئة المودالز
 */
function initializeModals() {
    const modals = document.querySelectorAll('.modal');
    modals.forEach(modal => {
        modal.addEventListener('hidden.bs.modal', function() {
            // إعادة تعيين النماذج عند إغلاق المودال
            const forms = modal.querySelectorAll('form');
            forms.forEach(form => form.reset());
        });
    });
}

/**
 * تهيئة النماذج
 */
function initializeForms() {
    // تحسين حقول الهاتف
    const phoneInputs = document.querySelectorAll('input[type="tel"]');
    phoneInputs.forEach(input => {
        input.addEventListener('input', formatPhoneNumber);
    });
    
    // تحسين حقول كلمة المرور
    const passwordInputs = document.querySelectorAll('input[type="password"]');
    passwordInputs.forEach(input => {
        addPasswordToggle(input);
    });
}

/**
 * تنسيق رقم الهاتف
 */
function formatPhoneNumber(event) {
    let value = event.target.value;
    
    // التأكد من وجود علامة + في البداية
    if (!value.startsWith('+')) {
        value = '+' + value.replace(/^\+*/, '');
    }
    
    // إزالة أي أحرف غير رقمية باستثناء +
    value = value.replace(/[^\d+]/g, '');
    
    // تحديد الطول الأقصى
    if (value.length > 15) {
        value = value.substring(0, 15);
    }
    
    event.target.value = value;
}

/**
 * إضافة زر إظهار/إخفاء كلمة المرور
 */
function addPasswordToggle(input) {
    const wrapper = document.createElement('div');
    wrapper.className = 'input-group';
    
    input.parentNode.insertBefore(wrapper, input);
    wrapper.appendChild(input);
    
    const toggleButton = document.createElement('button');
    toggleButton.className = 'btn btn-outline-secondary';
    toggleButton.type = 'button';
    toggleButton.innerHTML = '<i class="fas fa-eye"></i>';
    
    const buttonWrapper = document.createElement('div');
    buttonWrapper.className = 'input-group-append';
    buttonWrapper.appendChild(toggleButton);
    wrapper.appendChild(buttonWrapper);
    
    toggleButton.addEventListener('click', function() {
        const type = input.getAttribute('type') === 'password' ? 'text' : 'password';
        input.setAttribute('type', type);
        
        const icon = toggleButton.querySelector('i');
        icon.className = type === 'password' ? 'fas fa-eye' : 'fas fa-eye-slash';
    });
}

/**
 * معالج التحديث
 */
function handleRefresh(event) {
    const button = event.target.closest('button');
    const icon = button.querySelector('i');
    
    // إضافة تأثير الدوران
    icon.classList.add('fa-spin');
    button.disabled = true;
    
    // محاكاة التحديث
    setTimeout(() => {
        location.reload();
    }, 1000);
}

/**
 * معالج تبديل الاتصال
 */
function handleConnectionToggle(event) {
    const button = event.target.closest('button');
    const accountId = button.getAttribute('data-account-id');
    const isConnected = button.getAttribute('data-connected') === 'true';
    
    const action = isConnected ? 'disconnect' : 'connect';
    const confirmMessage = isConnected ? 
        'هل تريد قطع الاتصال بهذا الحساب؟' : 
        'هل تريد الاتصال بهذا الحساب؟';
    
    if (!confirm(confirmMessage)) return;
    
    toggleAccountConnection(accountId, action, button);
}

/**
 * تبديل اتصال الحساب
 */
async function toggleAccountConnection(accountId, action, button) {
    const originalText = button.innerHTML;
    button.innerHTML = '<i class="fas fa-spinner fa-spin me-1"></i> جاري المعالجة...';
    button.disabled = true;
    
    try {
        const response = await fetch(`/accounts/${accountId}/${action}`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            }
        });
        
        const data = await response.json();
        
        if (data.success) {
            showNotification(data.message || 'تم تنفيذ العملية بنجاح', 'success');
            setTimeout(() => location.reload(), 1500);
        } else {
            showNotification(data.message || 'فشل في تنفيذ العملية', 'danger');
        }
    } catch (error) {
        console.error('خطأ في الاتصال:', error);
        showNotification('حدث خطأ في الاتصال', 'danger');
    } finally {
        button.innerHTML = originalText;
        button.disabled = false;
    }
}

/**
 * معالج إرسال النماذج
 */
function handleFormSubmit(event) {
    const form = event.target;
    const submitButton = form.querySelector('button[type="submit"]');
    
    if (submitButton) {
        const originalText = submitButton.innerHTML;
        submitButton.innerHTML = '<i class="fas fa-spinner fa-spin me-2"></i>جاري الإرسال...';
        submitButton.disabled = true;
        
        // إعادة تفعيل الزر بعد 3 ثوان (في حالة عدم إعادة تحميل الصفحة)
        setTimeout(() => {
            submitButton.innerHTML = originalText;
            submitButton.disabled = false;
        }, 3000);
    }
}

/**
 * تحديث بيانات لوحة التحكم
 */
async function updateDashboardData() {
    try {
        const response = await fetch('/api/status');
        const data = await response.json();
        
        if (!data.error) {
            updateDashboardStats(data);
        }
    } catch (error) {
        console.error('خطأ في تحديث البيانات:', error);
    }
}

/**
 * تحديث إحصائيات لوحة التحكم
 */
function updateDashboardStats(data) {
    // تحديث عدد الحسابات
    const totalAccountsEl = document.querySelector('#totalAccounts');
    if (totalAccountsEl) {
        totalAccountsEl.textContent = data.total_accounts || 0;
    }
    
    const activeAccountsEl = document.querySelector('#activeAccounts');
    if (activeAccountsEl) {
        activeAccountsEl.textContent = data.active_accounts || 0;
    }
    
    // تحديث معدل النشاط
    const activityRateEl = document.querySelector('#activityRate');
    if (activityRateEl) {
        const rate = data.total_accounts > 0 ? 
            ((data.active_accounts / data.total_accounts) * 100).toFixed(1) : 0;
        activityRateEl.textContent = rate + '%';
    }
}

/**
 * تحديث الأوقات النسبية
 */
function updateRelativeTimes() {
    const timeElements = document.querySelectorAll('[data-time]');
    timeElements.forEach(element => {
        const timestamp = element.getAttribute('data-time');
        if (timestamp) {
            element.textContent = getRelativeTime(timestamp);
        }
    });
    
    // تحديث عناصر timeago
    const timeagoElements = document.querySelectorAll('.timeago');
    timeagoElements.forEach(element => {
        const datetime = element.getAttribute('datetime');
        if (datetime) {
            element.textContent = getRelativeTime(datetime);
        }
    });
}

/**
 * الحصول على الوقت النسبي
 */
function getRelativeTime(timestamp) {
    const now = new Date();
    const time = new Date(timestamp);
    const diffInSeconds = Math.floor((now - time) / 1000);
    
    if (diffInSeconds < 60) {
        return 'منذ لحظات';
    } else if (diffInSeconds < 3600) {
        const minutes = Math.floor(diffInSeconds / 60);
        return `منذ ${minutes} دقيقة`;
    } else if (diffInSeconds < 86400) {
        const hours = Math.floor(diffInSeconds / 3600);
        return `منذ ${hours} ساعة`;
    } else {
        const days = Math.floor(diffInSeconds / 86400);
        return `منذ ${days} يوم`;
    }
}

/**
 * إظهار تنبيه
 */
function showNotification(message, type = 'info', duration = CONFIG.NOTIFICATION_TIMEOUT) {
    // إنشاء عنصر التنبيه
    const alertDiv = document.createElement('div');
    alertDiv.className = `alert alert-${type} alert-dismissible fade show notification-toast`;
    alertDiv.style.cssText = `
        position: fixed;
        top: 20px;
        right: 20px;
        min-width: 300px;
        z-index: 1060;
        box-shadow: 0 4px 12px rgba(0,0,0,0.15);
    `;
    
    // أيقونة حسب نوع التنبيه
    let icon;
    switch (type) {
        case 'success':
            icon = 'fas fa-check-circle';
            break;
        case 'danger':
            icon = 'fas fa-exclamation-triangle';
            break;
        case 'warning':
            icon = 'fas fa-exclamation-circle';
            break;
        default:
            icon = 'fas fa-info-circle';
    }
    
    alertDiv.innerHTML = `
        <i class="${icon} me-2"></i>
        ${message}
        <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
    `;
    
    // إضافة التنبيه إلى الصفحة
    document.body.appendChild(alertDiv);
    notificationToasts.push(alertDiv);
    
    // إزالة التنبيه تلقائياً
    setTimeout(() => {
        if (alertDiv && alertDiv.parentNode) {
            alertDiv.remove();
            notificationToasts = notificationToasts.filter(toast => toast !== alertDiv);
        }
    }, duration);
    
    // تحديث موضع التنبيهات
    updateNotificationPositions();
}

/**
 * تحديث مواضع التنبيهات
 */
function updateNotificationPositions() {
    notificationToasts.forEach((toast, index) => {
        if (toast && toast.parentNode) {
            toast.style.top = (20 + (index * 80)) + 'px';
        }
    });
}

/**
 * نسخ النص إلى الحافظة
 */
function copyToClipboard(text) {
    if (navigator.clipboard) {
        navigator.clipboard.writeText(text).then(() => {
            showNotification('تم نسخ النص إلى الحافظة', 'success');
        }).catch(() => {
            fallbackCopyToClipboard(text);
        });
    } else {
        fallbackCopyToClipboard(text);
    }
}

/**
 * نسخ النص بالطريقة التقليدية
 */
function fallbackCopyToClipboard(text) {
    const textArea = document.createElement('textarea');
    textArea.value = text;
    textArea.style.position = 'fixed';
    textArea.style.left = '-999999px';
    textArea.style.top = '-999999px';
    document.body.appendChild(textArea);
    textArea.focus();
    textArea.select();
    
    try {
        document.execCommand('copy');
        showNotification('تم نسخ النص إلى الحافظة', 'success');
    } catch (err) {
        showNotification('فشل في نسخ النص', 'danger');
    }
    
    document.body.removeChild(textArea);
}

/**
 * تنسيق الأرقام العربية
 */
function formatNumber(number) {
    return number.toLocaleString('ar-SA');
}

/**
 * تأكيد العملية
 */
function confirmAction(message, callback) {
    if (confirm(message)) {
        callback();
    }
}

/**
 * تنظيف الموارد عند إغلاق الصفحة
 */
window.addEventListener('beforeunload', function() {
    if (refreshInterval) {
        clearInterval(refreshInterval);
    }
    
    // إزالة جميع التنبيهات
    notificationToasts.forEach(toast => {
        if (toast && toast.parentNode) {
            toast.remove();
        }
    });
});

/**
 * معالج الأخطاء العام
 */
window.addEventListener('error', function(event) {
    console.error('خطأ JavaScript:', event.error);
    showNotification('حدث خطأ غير متوقع', 'danger');
});

/**
 * معالج الأخطاء للطلبات المرفوضة
 */
window.addEventListener('unhandledrejection', function(event) {
    console.error('Promise مرفوض:', event.reason);
    showNotification('حدث خطأ في الاتصال', 'warning');
});

// تصدير الوظائف للاستخدام العام
window.TelegramBotManager = {
    showNotification,
    copyToClipboard,
    formatNumber,
    confirmAction,
    updateDashboardData
};

// رسالة تأكيد التحميل
console.log('✅ تم تحميل ملف JavaScript بنجاح');
