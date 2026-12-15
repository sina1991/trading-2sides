[فهرست](README.md) · [مسیر و شمارهٔ خط](INDEX.md)

# ۸. نقشهٔ اجزا و اسناد قبلی

## انتخاب مسیر درست

|جزء|نقطهٔ ورود و مسئولیت|سند مرتبط|
|---|---|---|
|Simulator|TwoSides.html و server.py، محاسبه و ارائهٔ فایل بدون اتصال به بروکر|[قواعد](../../README.md)، [VPS](../VPS.md)|
|Desktop اولیه|demo/desktop.sh و setup.sh، Overview محلی در overview.py و TwoSides.mq5|[DEMO](../DEMO.md)|
|Paper|lab.app، engine.Lab و Paper، تسویهٔ شبیه‌سازی‌شده و reader.py|[PHASE-LAB](../PHASE-LAB.md)|
|Probe|probe.py و snapshot.py برای تست اتصال و قرائت نشست|[HEADLESS](../HEADLESS.md)|
|Monitor|monitor.py، نسل درخواست و پایش مستقل نقش‌ها|[MONITOR](../MONITOR.md)|
|Manual|manual.py و manual.html، درخواست یک جفت دستی فاز یک|[MANUAL](../MANUAL.md)|
|Direct|direct.py ورودی و broker.py پیاده‌سازی دارای قابلیت معاملهٔ واقعی. مجوزهای Chain را برای Direct فرض نکنید|[DIRECT](../DIRECT.md)|
|Chain|chain.py، phase_policy.py و mt5_worker.py، زنجیرهٔ مستقل دمو|[جریان جاری](02-flow.md)، [انتشار](../RELEASE-LAB-NEXT.md)|

[MT5](../MT5.md) نقشهٔ اولیه است. [معماری](../ARCHITECTURE-STATUS.md) و [چک‌پوینت](../RELEASE-LAB-CHECKPOINT.md) برای تاریخچه‌اند. در تعارض با حالت نصب‌شده ابتدا TWOSIDES_ENTRY و نسخه را تشخیص دهید. [تغییرات](../../CHANGELOG.md) را با git log همان شاخه بخوانید.

## مالک هر تغییر

- رابط RTL در lab/templates است. index.html قاب و فرم حساب، chain.html زنجیره و زمان‌ها، manual.html جفت دستی و denied.html منع دسترسی را نمایش می‌دهند. app.py مسیرها و محافظ درخواست را می‌سازد. افزودن فیلد حساس به قالب ممنوع است.
- اتصال و مجوز شامل bind_demo برای تعویض نشست، demo_permissions برای مجوز ترمینال، defer_update برای پنجرهٔ به‌روزرسانی و probe برای شمارش فرایند است. عیب‌یابی ویندوز را در worker جدا از منطق میزبان انجام دهید.
- feeds ورودی و اعتبار زمانی را بررسی می‌کند. immediate آشکارساز داخلی است. برای تغییر جهت فقط مسیر Direct.enter و تست دو جهت را دنبال کنید. تغییر جهت در دو لایه باعث وارونگی دوگانه خواهد شد.
- وابستگی‌های پایتون لینوکس در lab/requirements.txt و بسته‌های پین‌شدهٔ ویندوز در scripts/windows-requirements.txt جدا هستند. برای ابزار میزبان، import رابط Flask را به worker منتقل نکنید.

## دسته‌بندی scripts

|منظور|فایل‌ها|
|---|---|
|سرویس شبیه‌ساز و Login|install.sh، install-login.sh، register_login.py|
|دسکتاپ اولیه و کنترل پیش‌نیاز|install-mt5-demo.sh، mt5-check.sh|
|نصب سرور اختصاصی و کپی فایل اجرایی|install-headless.sh، prepare-win.sh، portable.py، upgrade-probe-wine.sh|
|پنل و راه‌انداز|install-phase-lab.sh، twosides-lab.service، lab-launch.py|
|SSO و کاربر مشترک|install-lab-login.sh، add-login-user.py|
|ابزار مشاهده و تشخیص|check-python.py، check-monitor.py، check-permissions.py. برخی گزینه‌های ابزار آخر وضعیت را تغییر می‌دهند|
|پایش، آزمون و تغییر شناسهٔ مجاز|install-monitor.sh، rebind-demo.py|
|وصله‌های تاریخی Manual|update-demo-quotes.sh، update-demo-review.sh. قبل از استفاده نسخهٔ مجاز را چک کنید|
|استقرار Chain|prepare-phase-terminals.sh، enable-phase-chain.sh، update-lab-phases.sh، disable-phase-chain.sh|
|ورودی مستقل Direct|install-direct.sh خارج از جریان دمو|

## حدود مشخصات

پنج جایگاه و دو باخت روزانه در نسخهٔ مبنا پیاده شده‌اند. پیشنهادهای قدیمی چهار جایگاه، توقف سراسری با Equity ثابت ۵۴۰۰، فیلتر ساعت اروپا تا آمریکا، تقویم خبر و خروج پیش از خبر را به عنوان قابلیت فعال مستند نکنید. برای توسعهٔ آن‌ها ابتدا دامنهٔ فاز، مبنا، منطقهٔ زمانی و رفتار در نبود داده را مشخص کنید. اعداد نمونهٔ شبیه‌ساز، مبنای حساب زنده یا قرارداد شرکت پراپ نیستند.
