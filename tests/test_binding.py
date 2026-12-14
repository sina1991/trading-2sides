import runpy
import unittest

class BindingTests(unittest.TestCase):
    def test_require_match_and_idle(self):
        validate=runpy.run_path("scripts/rebind-demo.py")["validate"]
        states={i:dict(status="setup",accounts={"personal":dict(login="123",server="MetaQuotes-Demo")}) for i in (1,2,3)}
        self.assertEqual(validate(states,"personal")["login"],"123")
        states[2]["accounts"]["personal"]["login"]="999"
        with self.assertRaises(SystemExit):
            validate(states,"personal")
        states[2]["accounts"]["personal"]["login"]="123"
        states[3]["status"]="paired"
        with self.assertRaises(SystemExit):
            validate(states,"personal")

    def test_open_positions_block_switch(self):
        from unittest.mock import Mock,patch
        import sys
        mt=Mock()
        mt.terminal_info.return_value.path=r"C:\Personal"
        mt.account_info.return_value=Mock(login=123,trade_mode=0,server="MetaQuotes-Demo",currency="USD")
        mt.ACCOUNT_TRADE_MODE_DEMO=0
        mt.positions_get.return_value=(object(),)
        api=runpy.run_path("scripts/rebind-demo.py")
        scope={}
        with patch.dict(sys.modules,MetaTrader5=mt):
            exec(api["WORKER"].split("print(json.dumps")[0],scope)
        self.assertEqual(scope["run"](r"C:\Personal\terminal64.exe",api["digest"]("123"),
            dict(login="456",password="fake",server="MetaQuotes-Demo"),True),"EXPOSURE_OR_UNKNOWN")
        mt.login.assert_not_called()
        mt.order_send.assert_not_called()
