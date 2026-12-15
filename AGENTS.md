# Trading 2 Sides

For the opt-in EA branch read [EA-SYNC](docs/EA-SYNC.md). Preserve the demo.18 checkpoint. PersonalEA owns personal execution, Python only observes the exit. Never switch modes during a pair or replay an uncertain send.

- Read README.md, docs/VPS.md and docs/MT5.md first. Communicate in Persian. Keep RTL and offline single-file operation.
- TwoSides.html is the source. Keep sim pure and UI state isolated per tab. server.py serves only the allowlisted paths. Keep loopback binding and no external dependencies at runtime.
- Preserve three independent phases, five positions maximum per phase, two losses per simulated day, dynamic TP and fixed price distance. At defaults L costs 120 in every phase. LW must close at 6480, 6300 and 6360 respectively. Phase four is deferred.
- Never commit credentials or add live trading to the simulator. MT5 is a separate runtime. Keep EA experiments on isolated demo accounts.
- Run the checks below from the repository root with Node 18+ and Python 3. Test manual W/L, undo, playback, slider, switching tabs and stopping at five. On disposable Ubuntu test installation twice, health, restart and removal.
- Update docs and CHANGELOG.md for behavioral changes. Keep version in server.py aligned. Use a new immutable semantic version tag for an approved release. Report branch, SHA, checks and limitations.

```bash
clear
node tests/test.cjs
bash -n scripts/install.sh
python3 -m py_compile server.py
```
For releases update VERSION on main. The release workflow tests the installer twice before creating the tag and release for that commit.
