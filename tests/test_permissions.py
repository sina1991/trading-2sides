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
        self.read = lambda: scope["inspect"](self.mt, r"C:\Prop\terminal64.exe",
                                              hashlib.sha256(b"11").hexdigest())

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
