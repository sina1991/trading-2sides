# نصب و نگهداری

پیش‌نیازها و نصب اولیه در [README](../README.md) آمده‌اند. اجرای محلی بدون دسترسی ریشه نیز با python3 server.py ممکن است. وب‌سرور فقط روی 127.0.0.1 گوش می‌دهد و فقط صفحه، مسیر /TwoSides.html و /health را ارائه می‌کند. برای دسترسی شخصی تونل SSH را به کار ببرید. برای انتشار عمومی ابتدا TLS و احراز هویت را در پراکسی خود تنظیم کنید. نصب‌کننده Nginx، فایروال و سرویس ورود مشترک را تغییر نمی‌دهد.

## بررسی

```bash
clear
sudo systemctl status trading-2sides --no-pager
curl -fsS http://127.0.0.1:8790/health
sudo journalctl -u trading-2sides -n 50 --no-pager
```

انتظار می‌رود وضعیت active و پاسخ JSON با status برابر ok و نسخهٔ 1.0.0 باشد. اگر پورت اشغال است، از ریشهٔ مخزن پورت آزاد بدهید و مقصد تونل و بررسی سلامت را هم تغییر دهید.

```bash
clear
sudo env PORT=8791 bash scripts/install.sh
```

نصب‌کننده دو فایل برنامه را در /opt/trading-2sides کپی می‌کند، سرویس را با DynamicUser فعال و راه‌اندازی مجدد می‌کند و محتوای صفحه را با فایل مبدأ مقایسه می‌کند. در نصب مجدد پورت سفارشی را دوباره تعیین کنید. تنظیمات محلی فایل‌های مدیریت‌شده جایگزین می‌شوند. در خطای unmanaged ابتدا مالکیت و محتوای مسیر را بررسی کنید. اگر فقط مرورگر خطا دارد، تونل، پورت محلی و باز بودن ترمینال SSH را بررسی کنید.

## به‌روزرسانی و بازگشت

در نسخهٔ کاری تمیز، برای ارتقا مقدار VERSION را به تگ منتشرشدهٔ مقصد تغییر دهید. برای بازگشت، تگ قبلی را نصب کنید.

```bash
clear
VERSION=v1.0.0
git fetch origin tag "$VERSION" && git switch --detach "$VERSION" && sudo bash scripts/install.sh
```

## حذف نصب این پروژه

```bash
clear
sudo systemctl disable --now trading-2sides.service
sudo rm -f /etc/systemd/system/trading-2sides.service
sudo systemctl daemon-reload
sudo rm -f /opt/trading-2sides/{server.py,TwoSides.html,.managed}
sudo rmdir /opt/trading-2sides
```

## اتصال اختیاری به پنل مشترک x.30na.top

برای سرویس فعال روی 8790 و نصب موجود 30na-login با TLS معتبر از ریشهٔ همین شاخه اجرا کنید.

```bash
clear
sudo bash scripts/install-login.sh
```

این دستور با قفل نصب مشترک، سایت 30na-login-local، فهرست web/projects.html و projects.sqlite3 در /var/lib/30na-login را هماهنگ می‌کند. مسیر /trading-2sides/ با نشست مشترک باز می‌شود. بدون نشست باید 302 و زیرمسیر health باید 404 بدهد. مسیر مستقیم پورت عمومی ندارد. اگر پنل مرکزی بازسازی شد دستور را تکرار کنید. خطاهای بررسی بعد از تغییر باعث بازگرداندن فایل‌ها و تراکنش می‌شوند. اجرای مجدد با رکورد متفاوت متوقف می‌شود. حذف سرویس محلی ثبت پنل را حذف نمی‌کند.
