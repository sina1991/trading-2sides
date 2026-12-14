import os
import hashlib
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import patch
from test_direct import Terminal


class Permissions(unittest.TestCase):
    def setUp(self):
        src = runpy.run_path(str(Path(__file__).resolve().parents[1]/"scripts/check-permissions.py"))
        self.mt = Terminal(11, 0)
        self.mt.ACCOUNT_TRADE_MODE_DEMO = 0
        self.mt.a.server = "MetaQuotes-Demo"
        self.mt.t.path = r"C:\Prop"
        scope = {"__name__": "probe"}
        with patch.dict(sys.modules, MetaTrader5=self.mt):
            exec(src["WORKER"], scope)
        self.scope = scope
        self.read = lambda mode="read": scope["inspect"](self.mt, r"C:\Prop\terminal64.exe",
                                              hashlib.sha256(b"11").hexdigest(), mode)

    def test_permissions(self):
        self.mt.t.tradeapi_disabled = True
        self.mt.a.trade_expert = False
        self.assertEqual(self.read(), dict(terminal_trade_allowed=True, python_api_disabled=True,
                                          account_trade_allowed=True, account_expert_allowed=False))
        self.assertFalse(self.mt.sent)

    def test_mismatch(self):
        self.mt.a.login = 22
        self.assertEqual(self.read(), {"error":"DEMO_IDENTITY_MISMATCH"})
        self.mt.t.path = r"C:\Personal"
        self.assertEqual(self.read(), {"error":"WRONG_TERMINAL"})
        self.assertFalse(self.mt.sent)

    def test_enable_once(self):
        self.mt.t.trade_allowed = False
        calls = []
        def toggle():
            calls.append(1)
            self.mt.t.trade_allowed = True
            return True
        self.scope["focus"] = lambda path, login: toggle
        self.assertFalse(self.read()["terminal_trade_allowed"])
        self.assertFalse(self.read("preflight")["terminal_trade_allowed"])
        self.assertTrue(self.read("enable")["terminal_trade_allowed"])
        self.assertTrue(self.read("enable")["terminal_trade_allowed"])
        self.assertEqual(calls, [1])
        self.assertFalse(self.mt.sent)

    def test_refuse_unsafe_toggle(self):
        self.mt.t.trade_allowed = False
        self.scope["focus"] = lambda *args: None
        self.assertIn("MAIN_WINDOW", self.read("enable")["error"])
        self.mt.pos = object()
        self.assertEqual(self.read("enable")["error"],"EXPECTED_FLAT_ACCOUNTS")
        self.mt.a.trade_mode = 2
        self.assertEqual(self.read("enable")["error"],"DEMO_IDENTITY_MISMATCH")
        self.assertFalse(self.mt.sent)

    def test_focus_race(self):
        self.mt.t.trade_allowed = False
        def switch(path, login):
            self.mt.a.login = 99
            return lambda: self.fail("unexpected toggle")
        self.scope["focus"] = switch
        self.assertEqual(self.read("enable")["error"],"DEMO_IDENTITY_MISMATCH")

    def test_openbox_focus(self):
        src = runpy.run_path(str(Path(__file__).resolve().parents[1]/"scripts/check-permissions.py"))
        from types import SimpleNamespace
        calls = []
        windows = {"101":"22 - MetaQuotes-Demo: Demo", "102":"11 - MetaQuotes-Demo: Demo"}
        def run(cmd, **kwargs):
            calls.append(cmd[1:])
            result = {"search":"101\n102", "getwindowname":windows.get(cmd[-1],""),
                      "getactivewindow":"102"}.get(cmd[1],"")
            return SimpleNamespace(stdout=result.encode(), returncode=0)
        pin = hashlib.sha256(b"11").hexdigest()
        self.assertIsNone(src["xfocus"](pin, run))
        self.assertIn(["windowactivate","102"],calls)
        self.assertNotIn(["windowactivate","101"],calls)
        windows["101"] = windows["102"]
        calls.clear()
        self.assertEqual(src["xfocus"](pin, run), "X11_WINDOW_NOT_UNIQUE_OR_MISSING")
        self.assertFalse(any(c[0].startswith("window") for c in calls))

    def test_held_keys(self):
        self.mt.t.trade_allowed = False
        self.scope["focus"] = lambda *args: lambda: "MODIFIER_OR_E_HELD"
        self.assertEqual(self.read("enable")["error"],"MODIFIER_OR_E_HELD")
        self.assertFalse(self.mt.sent)

    def test_dry(self):
        root = Path(__file__).resolve().parents[1]
        src = runpy.run_path(str(root/"scripts/check-permissions.py"))
        worker = src["dry_source"]((root/"lab/mt5_worker.py").read_text())
        self.assertNotIn("order_send",worker)
        scope = {"__name__":"test"}
        with patch.dict(sys.modules, MetaTrader5=self.mt):
            exec(worker, scope)
        for role in ("prop","personal"):
            def run():
                return scope["dry"](self.mt,r"C:\Prop\terminal64.exe",
                                    hashlib.sha256(b"11").hexdigest(),role)
            self.mt.problem = ""
            result = run()
            self.assertEqual(result["stage"],"READY")
            self.assertEqual(result["sl"],1997.1 if role=="prop" else None)
            self.mt.problem = "stale"
            self.assertEqual(run()["stage"],"TICK_TIME")
            self.mt.problem = "check"
            self.assertEqual(run()["retcode"],1)
        self.assertFalse(self.mt.sent)

    def test_positions(self):
        from types import SimpleNamespace as NS
        src = runpy.run_path(str(Path(__file__).resolve().parents[1]/"scripts/check-permissions.py"))
        worker = src["positions_source"]()
        self.assertNotIn("order_send",worker)
        scope = {"__name__":"test"}
        with patch.dict(sys.modules,MetaTrader5=self.mt):
            exec(worker,scope)
        def read():
            return scope["positions"](self.mt,r"C:\Prop\terminal64.exe",
                                      hashlib.sha256(b"11").hexdigest())
        self.mt.pos = NS(symbol="XAUUSD",type=0,volume=.01,price_open=3703.71,
                         sl=3699,tp=3711,profit=1,magic=20301991)
        self.assertEqual(read()["positions"][0]["sl"],3699)
        self.mt.pos = None
        self.assertEqual(read()["open_count"],0)
        self.mt.positions_get = lambda: None
        self.assertEqual(read()["error"],"TRADE_STATE_UNKNOWN")
        self.assertFalse(self.mt.sent)


class ReviewRecovery(unittest.TestCase):
    def setUp(self):
        self.api = runpy.run_path(str(Path(__file__).resolve().parents[1]/"scripts/check-permissions.py"))

    def test_only_explicit_recovery_can_launch(self):
        guard = self.api["terminal_guard"]
        for mode in ("read", "dry", "enable", "positions"):
            self.assertEqual(guard(0, mode)["error"], "TERMINAL_MISSING")
        self.assertIsNone(guard(0, "recover"))
        self.assertEqual(guard(2, "recover")["error"], "DUPLICATE_TERMINAL")

    def test_duplicate_blocks_both(self):
        with self.assertRaises(SystemExit), patch("builtins.print"):
            self.api["recover_roles"](("PROP","PERSONAL"), lambda r: 2 if r=="PERSONAL" else 0,
                                      lambda *args: self.fail("unexpected launch"))

    def test_missing_session_after_init(self):
        with self.assertRaises(SystemExit), patch("builtins.print"):
            self.api["recover_roles"](("PROP",), lambda r: 0,
                                      lambda *args: {"error":"INIT"})

    def test_review_gate(self):
        with patch("pathlib.Path.read_bytes", return_value=b"test"), patch("http.client.HTTPConnection") as conn:
            res = conn.return_value.getresponse.return_value
            res.status = 200
            res.read.return_value = "<bdi>date · BUY · paired · prop open</bdi>".encode()
            with self.assertRaises(SystemExit):
                self.api["require_review"]()
            res.read.return_value = "<bdi>date · SELL · review · </bdi>".encode()
            self.api["require_review"]()

    def test_liveupdate_only_on_timeout_and_unique_terminal(self):
        from unittest.mock import Mock
        later = Mock(return_value=True)
        inspect = Mock(side_effect=[{"error":"INIT","code":-10005}, {"open_count":0}])
        with patch("builtins.print"):
            result = self.api["recover_session"]("PROP", inspect, lambda _: 1, later, Mock())
        self.assertEqual(result["open_count"], 0)
        later.assert_called_once_with("prop")
        for code, count in ((-6,1), (-10005,0), (-10005,2)):
            inspect = Mock(return_value={"error":"INIT","code":code})
            self.api["recover_session"]("PROP", inspect, lambda _: count, later, Mock())
            inspect.assert_called_once()
        self.assertEqual(later.call_count,1)

    def test_positions_retains_numeric_init_error_only(self):
        from unittest.mock import Mock
        mt = Mock()
        mt.initialize.return_value = False
        mt.last_error.return_value = (-10005, "private diagnostic")
        scope = {"__name__":"test"}
        with patch.dict(sys.modules, MetaTrader5=mt):
            exec(self.api["positions_source"](), scope)
        self.assertEqual(scope["positions"](mt, "path", "pin"),
                         {"error":"INIT", "code":-10005})
        mt.shutdown.assert_called_once()
        mt.order_send.assert_not_called()

    def test_runtime_preparation_targets_slot_and_checks_result(self):
        from lab.demo_permissions import prepare_terminal
        from unittest.mock import Mock
        env = dict(MT5_1_PROP=r"C:\Prop\terminal64.exe", MT5_READER_CMD='["wine", "python", "reader.py"]',
                   DEMO_PROP_SHA=hashlib.sha256(b"11").hexdigest())
        ready=dict(terminal_trade_allowed=True,python_api_disabled=False,
                   account_trade_allowed=True,account_expert_allowed=True)
        off=dict(ready,terminal_trade_allowed=False)
        with patch.dict(os.environ,env), patch('lab.probe.terminal_count',return_value=1), \
             patch('lab.broker.run_snapshot',side_effect=[off,ready]) as read, \
             patch('lab.demo_permissions.xfocus',return_value=None) as focus, \
             patch('lab.demo_permissions.Path.is_file',return_value=True):
            self.assertEqual(prepare_terminal(1,'prop',dict(login='11',server='MetaQuotes-Demo')),dict(state='ready'))
            self.assertEqual([x.args[1][-1] for x in read.call_args_list],['preflight','enable'])
            focus.assert_called_once_with(env['DEMO_PROP_SHA'],terminal=env['MT5_1_PROP'])
        with patch.dict(os.environ,env), patch('lab.probe.terminal_count',return_value=1), \
             patch('lab.broker.run_snapshot',return_value=dict(error='EXPECTED_FLAT_ACCOUNTS')), \
             patch('lab.demo_permissions.xfocus') as focus:
            self.assertEqual(prepare_terminal(1,'prop',dict(login='11',server='MetaQuotes-Demo'))['error'],'EXPECTED_FLAT_ACCOUNTS')
            focus.assert_not_called()

    def test_isolated_host_without_site_packages(self):
        import subprocess
        root = Path(__file__).resolve().parents[1]
        subprocess.run([sys.executable, "-I", "-S", "-B", "-c", """
import inspect, runpy, sys
api = runpy.run_path('scripts/check-permissions.py')
compile(api['positions_source'](), 'positions', 'exec')
compile(inspect.getsource(api['xfocus']), 'focus', 'exec')
assert 'flask' not in sys.modules and 'cryptography' not in sys.modules
"""], cwd=root, check=True)

    def test_upgrade_uses_lab_interpreter(self):
        scripts = Path(__file__).resolve().parents[1]/"scripts"
        for name in ("update-demo-quotes", "update-demo-review", "update-lab-phases"):
            code = (scripts/(name+".sh")).read_text()
            self.assertIn('"$app/venv/bin/python" -I -B scripts/check-permissions.py',code)
            self.assertNotIn("python3 -I scripts/check-permissions.py",code)
