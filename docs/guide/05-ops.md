[فهرست](README.md) · [اطلس ابزارها](08-atlas.md)

# ۵. راهنمای عملیات VPS

کاربر روزمره از پنل استفاده می‌کند. این فصل برای نگهدارندهٔ سرور است. همهٔ سرویس‌های معامله روی VPS هستند و دسکتاپ شخصی لازم نیست. نمونهٔ مشاهده‌شده Ubuntu 24.04 x86_64، دو CPU، حدود ۴ گیگابایت RAM و ۴ گیگابایت Swap بود. ظرفیت شش نشست هم‌زمان در این نمونه اثبات نشده است.

## ترتیب نصب از صفر

هر ردیف یک ایستگاه مستقل است. پیش از عبور خروجی را کنترل کنید. نصب‌کننده‌های قدیمی برای ارتقای کورکورانهٔ سرور فعال مناسب نیستند.

|مرحله|مسیر از ریشه|معیار عبور|
|---|---|---|
|دامنه و ورود|[مخزن Login](https://github.com/sina1991/login) و TLS دامنه|ورود تازه از مرورگر به projects موفق باشد|
|شبیه‌ساز|scripts/install.sh سپس scripts/install-login.sh|health محلی و مسیر /trading-2sides/ در پنل|
|دسکتاپ بدون VNC|[HEADLESS](../HEADLESS.md) و scripts/install-headless.sh|دو terminal64.exe و Python311، فعال بودن سرویس، باز شدن Lab پس از SSO. نصب پایه خودش install-phase-lab و install-lab-login را فرا می‌خواند|
|سازگاری Wine|scripts/upgrade-probe-wine.sh در مرحلهٔ Probe|prefix مستقل .wine11 و import Windows Python. نسخهٔ مشاهده‌شده Wine 11.23، MetaTrader5 5.0.6231 و NumPy 1.26.4|
|دو اتصال فاز اول|ثبت دو حساب دمو در پنل|دو هویت متمایز و موجودی تازه. هیچ سفارشی برای احراز اتصال لازم نیست|
|پایش|[MONITOR](../MONITOR.md) و scripts/install-monitor.sh|پس از فعال‌سازی، check-monitor.py برای هر دو سه خواندن تازه ببیند|
|آزمون دستی|[MANUAL](../MANUAL.md) و scripts/install-monitor.sh --demo-test|پین‌های فاز اول و 59-demo-test.conf آماده. سفارش آزمایشی فقط در صورت درخواست مجزا|
|چهار جایگاه جدید|scripts/prepare-phase-terminals.sh|در drive_c مسیرهای Phase2Prop، Phase2Personal، Phase3Prop و Phase3Personal ایجاد شوند. فقط فایل اجرایی کپی می‌شود|
|زنجیره|scripts/enable-phase-chain.sh پس از اتمام کار Manual|60-direct.conf شامل TWOSIDES_ENTRY=chain و TWOSIDES_SIGNAL=immediate. هیچ فازی خودبه‌خود شروع نشود|

نصب دمو را با install-direct.sh ترکیب نکنید. نام 60-direct.conf و توضیح قدیمی read-only در systemd برای تشخیص حالت کافی نیستند. فرایند مؤثر و عنوان پنل را بررسی کنید.

## بررسی بدون سفارش

```bash
clear
cd /root/trading-2sides || exit 1
git log -1 --oneline
cat LAB_VERSION /opt/twosides-lab/lab/version.py
systemctl is-active nginx trading-2sides twosides-demo twosides-lab
nginx -t
curl -fsS http://127.0.0.1:8790/health
curl -sS -o /dev/null -w '%{http_code}\n' https://trade.30na.top/trading-2sides-lab/
pid=$(systemctl show -p MainPID --value twosides-lab)
if [ "$pid" -gt 0 ]; then
  tr '\0' '\n' < "/proc/$pid/environ" | grep -E '^(TWOSIDES_ENTRY|TWOSIDES_SIGNAL|WINEPREFIX)='
fi
free -h
df -h /
```

۳۰۲ بدون نشست معمولاً ارجاع به Login است. با نشست تازه باز شدن Overview و صفحهٔ فاز را هم بررسی کنید. اگر سیگنال داخلی فعال است، `python3 -B -m lab.immediate` از ریشه صرفاً تازه‌ترین زمان M1 را از شبکه می‌خواند. نتیجهٔ سالم داده، مجوز یا اتصال معاملاتی را اثبات نمی‌کند.

## ارتقای نصب موجود

در بازهٔ نگهداری، کاربران از فرم‌ها خارج باشند. ابتدا وضعیت سه دفتر و نبود درخواست در پرواز، پوزیشن و سفارش معلق را در **هر شش جایگاه** بررسی کنید. نصاب کنترل زندهٔ همهٔ فازها را تضمین نمی‌کند. اگر مشاهده ممکن نیست، ارتقا را تا تأیید وضعیت به تعویق بیندازید. پشتیبان سازگار از state و کلید جداگانه داشته باشید. تغییر صرف دفترچه به نصب احتیاج ندارد.

برای ارتقای تأییدشدهٔ Lab از checkout نسخهٔ انتخاب‌شده، طبق [یادداشت انتشار](../RELEASE-LAB-NEXT.md) با root اجرا کنید.

```bash
clear
cd /root/trading-2sides || exit 1
git status --short
git log -1 --oneline
bash scripts/update-lab-phases.sh
```

مسیر Backup را ثبت کنید. نسخهٔ Overview، اتصال و تطبیق بالانس و نبود ورود جدید را دوباره بررسی کنید. برای بازگرداندن کد در شرایط مشابه، مسیر واقعی چاپ‌شده را جایگزین کنید.

```bash
clear
cd /root/trading-2sides || exit 1
bash scripts/update-lab-phases.sh --rollback /root/twosides-phases.XXXXXXXX
```

بازگشت کد دفتر یا سفارش بروکر را برنمی‌گرداند. disable-phase-chain.sh برای بازگشت به Manual در حالت بیکار است.

## عیب‌یابی بر اساس نشانه

|نشانه|اولین بررسی|
|---|---|
|۵۰۲ فقط برای ورود تازه|اگر لاگ callback حاوی upstream sent too big header است، تنظیم موفق قبلی در همان location برابر `proxy_buffer_size 32k`، `proxy_buffers 8 32k`، `proxy_busy_buffers_size 64k` بود. حفظ proxy_pass، بررسی nginx -t و ورود تازه لازم است. این سابقه تضمین وجود تنظیم در نصب جدید نیست|
|۴۰۴ Lab یا ۴۰۳ فرم|مسیر با اسلش انتهایی و ثبت در Login، سپس [هویت و Origin](04-data.md)|
|Private key file required|مسیر LoadCredential، ACL و محل جدا از state را بررسی کنید. کلید تازه برای دفتر قبلی نسازید|
|PYTHON_STARTUP یا WinError 6|check-python.py و مسیر stdin را بررسی کنید. در نمونهٔ Wine، pipe موفق و memfd ناموفق بود|
|WINE_TIMEOUT یا MT5_INIT -10005|prefix، شمار ترمینال همان نقش، پنجرهٔ LiveUpdate و پیشرفت لاگ را بررسی کنید. اجرای مکرر می‌تواند ترمینال تکراری بسازد|
|TERMINAL_TRADING_DISABLED|چهار وضعیت terminal_trade_allowed، python_api_disabled، account_trade_allowed، account_expert_allowed باید به ترتیب True، False، True، True باشند. فعال‌کردن Algo یک تغییر مجزاست|
|INVALID_QUOTE یا TICK_TIME|quote تا حدود ۴ ثانیه برای دمو صبر می‌کند. سن عادی از منفی ۲ تا ۱۵ ثانیه است. استثنای مشاهده‌شدهٔ ۷۲۰۰ ثانیه برای طلای دمو به تیک پیش‌رونده نیاز دارد|
|قطع یا منقضی پس از passed|زمان آخرین مشاهده و وضعیت پایان فاز را جدا بررسی کنید. برای تأیید ماندهٔ پایانی مشاهدهٔ تازه لازم است|
|history_unavailable یا review|[روال تطبیق](03-recovery.md). پاک‌کردن SQLite یا ارسال مجدد راه بازیابی نیست|
