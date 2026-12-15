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
        if self.pos and "position" not in req:
            self.pos.profit = 0.0
            self.pos.comment = req["comment"]
            self.pos.price_open = ack.price
            self.pos.time_msc = time.time_ns() // 1000000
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
        self.addCleanup(self.wait_poll, self.lab)
        self.lab.transport = self.snapshot

    def snapshot(self, i, role, credentials, op, params):
        self.assertEqual((i, op, params), (1, "snapshot", {}))
        a = self.mt[role].a
        return dict(connected=True, login=str(a.login), server=a.server,
                    currency=a.currency, balance=a.balance, equity=a.equity)

    def wait_poll(self, lab):
        for _ in range(300):
            if not lab.public(1)["polling"]:
                return
            time.sleep(.01)
        self.fail("monitor stalled")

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

    def delayed(self, mode):
        m = self.mt["prop"]
        original = m.history_deals_get
        def align():
            m.pos.ticket = m.pos.identifier = m.history[0].position_id = 1
        m.after = align
        reads = []
        def history(position=None, ticket=None):
            reads.append((position, ticket))
            if mode == "ticket" and ticket == 1:
                return original(1)
            if mode == "late" and len(reads) >= 5:
                return original(1)
            return ()
        m.history_deals_get = history
        m.history_orders_get = lambda ticket: ()
        return m

    def run_pair(self):
        self.start()
        with patch("lab.mt5_worker.time.sleep"):
            self.lab.step(1)
        self.assertEqual(len(self.mt["prop"].sent), 1)
        return self.trial()["legs"]["prop"]["open"]

    def test_empty_history_done(self):
        self.delayed("empty")
        ack = self.run_pair()
        self.assertEqual((ack["code"], ack["attempts"], ack["evidence"]),
                         (10009, 5, "exact_position"))
        self.assertEqual(self.trial()["state"], "paired")

    def test_late_history(self):
        self.delayed("late")
        ack = self.run_pair()
        self.assertEqual((ack["attempts"], ack["evidence"]), (3, "deal"))

    def test_ticket_history(self):
        self.delayed("ticket")
        ack = self.run_pair()
        self.assertEqual((ack["attempts"], ack["evidence"]), (1, "deal"))

    def test_wrong_identifier(self):
        m = self.delayed("empty")
        m.after = None
        self.assertEqual(self.run_pair()["reason"], "position_order_mismatch")
        self.assertFalse(self.mt["personal"].sent)

    def test_wrong_comment(self):
        m = self.mt["prop"]
        send = m.order_send
        def altered(req):
            ack = send(req)
            m.pos.comment = "other"
            return ack
        m.order_send = altered
        self.assertEqual(self.run_pair()["reason"], "position_conflict")
        self.assertFalse(self.mt["personal"].sent)

    def test_conflicting_order_history(self):
        from types import SimpleNamespace
        m = self.delayed("empty")
        m.history_orders_get = lambda ticket: (SimpleNamespace(ticket=ticket, position_id=2),)
        self.assertEqual(self.run_pair()["reason"], "order_conflict")
        self.assertFalse(self.mt["personal"].sent)

    def test_recheck_before_release(self):
        self.start()
        self.boot()
        uid = self.trial()["id"]
        with self.assertRaises(ValueError):
            self.lab.reconcile(uid, release=True)
        self.lab.reconcile(uid)
        self.mt["personal"].orders_get = lambda: (object(),)
        self.lab.reconcile(uid, release=True)
        self.assertEqual(self.trial()["state"], "review")
        self.mt["personal"].orders_get = lambda: ()
        self.lab.reconcile(uid)
        self.mt["prop"].t.connected = False
        self.lab.reconcile(uid, release=True)
        self.assertEqual(self.trial()["state"], "review")
        self.mt["prop"].t.connected = True
        self.lab.reconcile(uid)
        self.lab.reconcile(uid, release=True)
        self.boot()
        self.assertEqual(self.trial()["state"], "reconciled")
        self.assertFalse(self.lab.load(1)["quotes"])
        self.assertTrue(all(op == "inspect" for _, op in self.ops))

    def test_review_form_with_position(self):
        self.mt["personal"].problem = "timeout"
        self.run_pair()
        c = create(self.lab, "test").test_client()
        origin = "http://127.0.0.1:8792"
        kw = dict(base_url=origin, auth=("operator", "test"))
        html = c.get("/demo", **kw).text
        data = dict(csrf=re.search('name=csrf value="([^"]+)', html)[1],
                    id=self.trial()["id"], action="demo_inspect", confirm="demo")
        self.assertEqual(c.post("/phase/1", data=data, headers={"Origin":origin}, **kw).status_code, 303)
        html = c.get("/demo", **kw).text
        self.assertIn("Entry 2000.1", html)
        self.assertNotIn("demo_release", html)
        self.assertEqual(self.trial()["state"], "review")

    def test_restart_in_flight(self):
        self.start()
        for state in ("sending", "closing"):
            self.wait_poll(self.lab)
            s = self.lab.load(1)
            s["trial"]["state"] = state
            self.lab.save(1, s)
            self.boot()
            self.lab.step(1)
            self.assertEqual(self.trial()["state"], "review")
            self.assertFalse(self.ops)

    def test_close_waits_for_history_without_resend(self):
        self.run_pair()
        m = self.mt["prop"]
        history = m.history_deals_get
        reads = []
        def delayed_exit(position):
            reads.append(position)
            return () if len(reads) == 1 else history(position)
        m.history_deals_get = delayed_exit
        self.lab.close_pair(self.trial()["id"])
        with patch("lab.mt5_worker.time.sleep"):
            self.lab.step(1)
        self.assertEqual(self.trial()["state"], "closed")
        self.assertEqual(self.trial()["legs"]["prop"]["close"]["attempts"], 2)
        self.assertEqual([len(mt.sent) for mt in self.mt.values()], [2, 2])
        self.assertTrue(all(mt.pos is None for mt in self.mt.values()))

    def test_review_uses_monitor_without_trade_or_unlock(self):
        self.start()
        self.boot()
        with patch("lab.monitor.terminal_count", side_effect=lambda i,r: int(r=="personal")), \
                patch.object(self.lab, "transport", wraps=self.snapshot) as probe:
            self.lab.step(1)
            self.wait_poll(self.lab)
        calls = {c.args[1]: c.args[2] for c in probe.call_args_list}
        self.assertIn("password", calls["prop"])
        self.assertNotIn("password", calls["personal"])
        self.assertFalse(self.ops)
        self.assertEqual(self.trial()["state"], "review")
        self.assertEqual(self.lab.load(1)["quotes"]["prop"]["balance"], 6000)
        with self.assertRaises(ValueError):
            self.start()

    def test_review_wrong_pin_never_starts_monitor(self):
        self.start()
        self.boot()
        self.lab.pins["personal"] = "wrong"
        with patch("lab.monitor.Monitor.step") as monitor:
            self.lab.step(1)
            monitor.assert_not_called()
        self.assertEqual(self.trial()["state"], "review")
        self.assertFalse(self.ops)

    def test_unavailable_history_requires_exact_live_identity(self):
        m = self.delayed("empty")
        m.history_deals_get = lambda **kwargs: None
        m.history_orders_get = lambda **kwargs: None
        self.assertEqual(self.run_pair()["evidence"], "exact_position")
        self.assertEqual(self.trial()["state"], "paired")
        self.assertEqual(len(self.mt["personal"].sent), 1)
