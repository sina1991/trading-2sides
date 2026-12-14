import hashlib
import os
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from cryptography.fernet import Fernet
from lab.app import create
from lab.manual import Manual
from lab.mt5_worker import execute
from test_direct import Terminal


class Demo(Terminal):
    ACCOUNT_TRADE_MODE_DEMO = 0

    def order_send(self, req):
        ack = super().order_send(req)
        ack.price = 2000 if req["type"] else 2000.1
        return ack


class ManualTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "db"
        self.key = Fernet.generate_key()
        self.mt = {"prop": Demo(11, 0), "personal": Demo(22, 0)}
        self.ops = []
        pins = {"DEMO_"+r.upper()+"_SHA": hashlib.sha256(str(m.a.login).encode()).hexdigest()
                for r,m in self.mt.items()}
        env = patch.dict(os.environ, pins)
        env.start()
        self.addCleanup(env.stop)
        self.boot()
        for r,m in self.mt.items():
            m.a.server = "MetaQuotes-Demo"
            self.lab.register(1,r,str(m.a.login),m.a.server,"fake")
        self.lab.toggle(1,True,self.lab.tokens[1])
        s = self.lab.load(1)
        for r,m in self.mt.items():
            s["quotes"][r] = dict(connected=True, balance=m.a.balance, equity=m.a.equity,
                                  since=time.time(), checked=time.time(), currency="USD",samples=3)
        self.lab.save(1,s)

    def call(self,r,c,op,p):
        self.assertNotIn("password",c)
        self.ops.append((r,op))
        return execute(self.mt[r],c,op,p)

    def boot(self):
        self.lab = Manual(self.path,self.key,self.call)
        self.addCleanup(self.lab.db.close)

    def start(self,side="BUY"):
        self.lab.submit(side,self.lab.tokens[1],2,5,dict(prop=1,personal=3))

    def trial(self):
        return self.lab.load(1)["trial"]

    def test_buy_close(self):
        self.assertFalse(self.ops)
        self.start()
        with self.assertRaises(ValueError):
            self.start()
        self.lab.step(1)
        self.assertEqual(self.trial()["state"],"paired")
        a,b = [m.sent[0] for m in self.mt.values()]
        self.assertEqual([a["type"],b["type"],a["volume"],b["volume"]],[0,1,.01,.01])
        self.assertIn("sl",a)
        self.assertIn("tp",a)
        self.assertNotIn("sl",b)
        self.assertNotIn("tp",b)
        self.lab.close_pair(self.trial()["id"])
        self.lab.step(1)
        self.assertEqual(self.trial()["state"],"closed")
        self.assertEqual([r for r,o in self.ops if o=="close"],["prop","personal"])
        self.assertEqual(self.lab.load(1)["count"],0)

    def test_sell_tp_restart(self):
        self.start("SELL")
        self.lab.step(1)
        self.assertEqual([m.sent[0]["type"] for m in self.mt.values()],[1,0])
        self.boot()
        self.mt["prop"].exit(5,5)
        self.lab.step(1)
        self.assertEqual(self.trial()["state"],"closed")
        self.assertEqual(self.trial()["legs"]["prop"]["status"]["net"],5)
        self.assertEqual([len(m.sent) for m in self.mt.values()],[1,2])

    def test_real_block(self):
        self.mt["personal"].a.trade_mode=2
        self.start()
        self.lab.step(1)
        self.assertEqual(self.trial()["state"],"blocked")
        self.assertFalse(any(m.sent for m in self.mt.values()))

    def test_disabled(self):
        self.mt["personal"].t.tradeapi_disabled=True
        self.start()
        self.lab.step(1)
        self.assertIn("TERMINAL_TRADING_DISABLED", self.trial()["stage"])
        self.assertFalse(any(m.sent for m in self.mt.values()))

    def test_pin(self):
        self.lab.pins["prop"]="wrong"
        with self.assertRaises(ValueError):
            self.start()
        self.assertFalse(self.ops)

    def test_interrupted(self):
        self.start()
        self.boot()
        self.lab.step(1)
        self.assertFalse(self.ops)
        self.assertEqual(self.trial()["state"],"review")

    def test_partial(self):
        self.mt["prop"].problem="partial"
        self.start()
        self.lab.step(1)
        self.boot()
        self.lab.step(1)
        self.assertEqual([len(m.sent) for m in self.mt.values()],[1,0])
        self.assertEqual(self.trial()["state"],"review")

    def test_uncertain(self):
        self.mt["personal"].problem="timeout"
        self.start()
        self.lab.step(1)
        self.lab.step(1)
        self.assertEqual(self.trial()["state"],"review")
        self.assertEqual([len(m.sent) for m in self.mt.values()],[1,1])
        with self.assertRaises(ValueError):
            self.lab.toggle(1,False,self.lab.tokens[1])

    def test_recover_missing_terminal(self):
        from lab.manual import demo_call
        self.start()
        self.lab.step(1)
        self.boot()
        self.lab.send_demo = demo_call
        with patch("lab.manual.terminal_count", return_value=0), patch.object(
            self.lab, "check", return_value=False
        ) as probe:
            self.lab.step(1)
            self.lab.step(1)
            probe.assert_called_once()
        self.assertIn("warning", self.trial())
        self.lab.send_demo = self.call
        self.mt["prop"].exit(4,-2)
        self.lab.step(1)
        self.assertEqual(self.trial()["state"],"closed")
        self.assertEqual([len(m.sent) for m in self.mt.values()],[1,2])

    def test_stale(self):
        s=self.lab.load(1)
        s["quotes"]["prop"]["checked"]-=60
        self.lab.save(1,s)
        with self.assertRaises(ValueError):
            self.start()
        self.assertFalse(self.ops)

    def test_forms(self):
        c=create(self.lab,"test").test_client()
        origin="http://127.0.0.1:8792"
        kw=dict(base_url=origin,auth=("operator","test"))
        html=c.get("/demo",**kw).text
        self.assertIn("Test BUY",html)
        self.assertNotIn("http-equiv",html)
        data=dict(csrf=re.search('name=csrf value="([^"]+)',html)[1],action="demo_open",
                  side="BUY",ticket=self.lab.tokens[1],sl=2,tp=3,dev_prop=1,dev_personal=1)
        def post(i):
            return c.post("/phase/"+str(i),data=data,headers={"Origin":origin},**kw).status_code
        self.assertEqual(post(1),400)
        data["confirm"]="demo"
        self.assertEqual(post(2),400)
        self.assertEqual(post(1),303)
        self.assertEqual(post(1),400)
        self.lab.step(1)
        self.assertIn("Close Pair",c.get("/phase/1",**kw).text)
        self.assertNotIn("Close Pair",c.get("/",**kw).text)
