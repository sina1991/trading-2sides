[فهرست](README.md) · [عملیات](05-ops.md)

# ۴. قرارداد داده، پنل و دسترسی

## مسیر درخواست

مرورگر → HTTPS روی trade.30na.top → Nginx و oauth2-proxy و Keycloak → سوکت `/run/twosides-lab/gateway.sock` → Flask. مسیر داخلی 127.0.0.1:8792 با Basic اپراتور برای ابزار محلی است. پورت 8790 متعلق به شبیه‌ساز است.

|مسیر زیر /trading-2sides-lab|کار|
|---|---|
|GET /|Overview، خواندن وضعیت فازها|
|GET /phase/1 تا /phase/3|فرم و خلاصهٔ فاز|
|POST همان فاز|action و csrf و فیلدهای فرم همان حالت|
|GET /demo|آزمون دستی در runtime مربوطه. در Chain ممکن است 404 باشد|

`app.create` فرم را به روش موتور هدایت می‌کند. register و test برای حساب، margin_check برای آمادگی، start و stop برای اجرا، chain_* برای [بازیابی](03-recovery.md). monitor_on/off مربوط به پایش، demo_open/close/inspect/release به Manual و settle به مسیر Paper تعلق دارند. نام action به تنهایی مجوز اجرا نیست. برای تغییر UI ابتدا public، قالب و سپس شرط POST متناظر را ببینید.

- guard میزبان داخلی دقیق و نبود query را کنترل می‌کند. در SSO مقایسهٔ X-Lab-Email یا X-Lab-Subject معتبر با اپراتور انجام می‌شود. LAB_ALL_SSO_DOMAIN می‌تواند دامنهٔ مجاز مشترک اضافه کند. فقط پراکسی مورد اعتماد باید هدر هویت را بسازد. کاربران مشترک همان دفتر و کنترل پنل را می‌بینند. مجوز مدیریت Keycloak جداست.
- POST نیازمند Origin مطابق، `application/x-www-form-urlencoded` و csrf جاری است. پس از restart فرم قدیمی را تازه کنید. FORM_ORIGIN به دامنه و پراکسی، FORM_TYPE به نوع درخواست و FORM_CSRF به فرم برمی‌گردد. SSO_* پیش از لایهٔ معاملاتی رخ می‌دهد.
- app.main قفل فرایند می‌گیرد. مسیر حالت `/var/lib/twosides-demo/.local/state/twosides-lab/` در نصب استاندارد است. فایل Chain و Manual و Probe با نام direct.sqlite و فایل پیش‌فرض Paper با نام state.sqlite است. تغییر runtime می‌تواند همان دفتر Direct را ببیند. running_trial از نادیده‌گرفتن آزمون دستی فعال جلوگیری می‌کند.
- جدول `phases(id INTEGER PRIMARY KEY, payload BLOB)` یک سند JSON رمز‌شده با Fernet برای هر فاز نگه می‌دارد. Lab.save رویداد زمان‌دار را اضافه و سند را در تراکنش جایگزین می‌کند. db_lock دسترسی SQLite و RLock هر فاز عملیات آن فاز را هماهنگ می‌کنند. این قفل‌ها تراکنش توزیع‌شده با بروکر نمی‌سازند.

## واژه‌نامهٔ سند

|فیلد|معنی و قاعده|
|---|---|
|accounts، quotes|ثبت محرمانهٔ نقش‌ها و آخرین مشاهده. نشست باز می‌تواند بدون ارسال مجدد رمز خوانده شود|
|settings، base، personal_base، target|پارامترها و مبناهای زنجیره. با تغییر Equity بازنویسی نشوند|
|status، reason، stage، history|وضعیت، پیام جاری، محل بررسی، وقایع با زمان epoch|
|day، losses، day_pnl، pnl، personal_pnl|روز بروکر، تعداد باخت و نتیجهٔ روز، تغییر تجمعی دو حساب|
|last، armed_at، count|زمان سیگنال مصرف‌شده، مرز شروع انتظار، تعداد جفت‌های وارد مسیر اجرا|
|pair[role]|intent، پاسخ open، receipt و اطلاعات close در صورت وجود|
|closed، archives|دفتر تسویهٔ جاری و زنجیره‌های قدیمی. خروجی عمومی Chain تعداد بایگانی را می‌دهد|
|inspection، recovery_error، exit_only|مشاهدهٔ بروکر، مانع تطبیق، محدودیت فقط خروج|
|margin_report، binding_error، feed_wait|آمادگی، خطای اتصال جایگاه، زمان تلاش بعدی داده|

## تغییر امن

برای فیلد جدید، مقدار پیش‌فرض initial، خواندن سند قدیمی بدون فیلد، ذخیره، بازیابی، public، بایگانی و تست restart را با هم بررسی کنید. public نباید accounts خام، کلید، رمز یا بایگانی محرمانه را تحویل دهد. فقط شناسهٔ ماسک‌شده در گزارش. فایل‌های vault و operator از systemd LoadCredential و خارج از مسیر state می‌آیند. نسخهٔ پشتیبان کلید را جدا از پایگاه نگه دارید. Wine نیز می‌تواند نشست محلی داشته باشد. پوشهٔ prefix را منتشر نکنید. رمزهای قبلاً افشاشده را تعویض کنید و هرگز خروجی کامل محیط، کوکی یا URL بازگشت OAuth را به تیکت اضافه نکنید.
