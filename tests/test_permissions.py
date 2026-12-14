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
