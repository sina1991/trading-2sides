# Trading 2 Sides

- Read README.md, docs/VPS.md and docs/MT5.md first. Communicate in Persian. Keep RTL and offline single-file operation.
- TwoSides.html is the source. Keep sim pure and UI state isolated per tab. server.py serves only the allowlisted paths. Keep loopback binding and no external dependencies at runtime.
- Preserve three independent phases, five positions maximum per phase, two losses per simulated day, dynamic TP and fixed price distance. At defaults L costs 120 in every phase. LW must close at 6480, 6300 and 6360 respectively. Phase four is deferred.
- Never commit credentials or add live trading to the simulator. MT5 is future work with separate authorization and demo tests.
- Run the checks below from the repository root with Node 18+ and Python 3. Test manual W/L, undo, playback, slider, switching tabs and stopping at five. On disposable Ubuntu test installation twice, health, restart and removal.
- Update docs and CHANGELOG.md for behavioral changes. Keep version in server.py aligned. Use a new immutable semantic version tag for an approved release. Report branch, SHA, checks and limitations.

```bash
clear
node tests/test.cjs
bash -n scripts/install.sh
python3 -m py_compile server.py
```
For releases update VERSION on main. The release workflow tests the installer twice before creating the tag and release for that commit.

## موتور اجرای آزمایشی 0.4.0

- دستور نصب و مسیر آزمون دمو در [راهنمای نسخهٔ 0.4.0](docs/PERFORMANCE-V040.md) آمده است. سرویس و حساب‌های دمو باید از نسخهٔ در حال اجرا مستقل باشند.
- برای هر ترمینال یک Worker ماندگار وجود دارد. فقط همان حسابِ تأییدشدهٔ دمو اجازهٔ استفاده از Worker را دارد. عملیات ارسال بی‌پاسخ را تکرار نکنید و شواهد بروکر را بررسی کنید.
- در تغییر مسیر خروج، تطبیق شناسهٔ پوزیشن، رزرو عملیات پیش از ارسال و ذخیرهٔ نتیجهٔ نامعلوم را حفظ کنید. زمان یکنواخت برای مدت اجرای داخلی است و زمان بروکر برای مقایسهٔ معامله‌ها باید به ساعت مشترک تبدیل شود.
- برای تغییرات داشبورد و موتور، `python3 -m unittest discover -s tests -p test_account_dashboard.py` را اجرا کنید. نتیجهٔ تست محلی و آزمون زندهٔ MT5 را جداگانه گزارش کنید.
