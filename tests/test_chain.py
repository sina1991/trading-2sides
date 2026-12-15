import os
import hashlib
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from cryptography.fernet import Fernet
from lab.chain import Chain, transport
from lab.mt5_worker import execute
from lab.app import create
from test_manual import Demo
from test_lab import payload, DAY


class ChainTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now=595
        clock=patch("time.time",side_effect=lambda:self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.mt={(i,r):Demo(100*i+n,0) for i in (1,2,3) for r,n in (("prop",1),("personal",2))}
        for (i,r),mt in self.mt.items():
            mt.a.server="MetaQuotes-Demo"
            mt.a.margin_free=mt.a.balance
            mt.order_calc_margin=lambda kind,symbol,volume,price: volume*price
            mt.a.balance=6000 if r=="prop" else 2000
        self.calls=[]
        def call(i,r,c,op,p):
            self.calls.append((i,r,op))
            if op=="snapshot":
                a=self.mt[i,r].a
                return dict(login=str(a.login),server=a.server,balance=a.balance,equity=a.equity,
                            currency="USD",connected=True)
            return execute(self.mt[i,r],dict(c,role=r,manual_demo=True,chain_demo=True),op,p)
        self.path=Path(self.tmp.name)/"db"
        self.key=Fernet.generate_key()
        self.call=call
        self.lab=Chain(self.path,self.key,transport=call,clock=lambda:self.now,source=lambda:payload())
        self.addCleanup(self.lab.db.close)
        for (i,r),mt in self.mt.items():
            self.lab.register(i,r,str(mt.a.login),mt.a.server,"fake")
            self.lab.test(i,r)
        self.cfg={r:dict(symbol="XAUUSD",volume=.01,deviation=30,**({"sl":120} if r=="prop" else {}))
                  for r in ("prop","personal")}

    def start(self,i):
        self.lab.start(i,self.cfg,DAY)
        self.now=(self.now//60+1)*60

    def step(self,i):
        self.lab.step(i,lambda:payload(self.now))
        return self.lab.load(i)

    def test_all_phase_targets_and_opposite_entry(self):
        for i,target in ((1,6480),(2,6300),(3,6360)):
            self.start(i)
            s=self.step(i)
            self.assertEqual((s["status"],s["target"]),("paired",target))
            a,b=(self.mt[i,r] for r in ("prop","personal"))
            self.assertEqual((a.sent[0]["type"],b.sent[0]["type"]),(1,0))
            self.assertGreater(b.sent[0]["sl"],0)
            self.assertNotIn("tp",b.sent[0])
            a.exit(5,target-6000)
            s=self.step(i)
            self.assertEqual(s["status"],"passed")
            self.assertIsNone(b.pos)
            if i<3:
                self.assertEqual(self.lab.load(i+1)["status"],"setup")

    def test_five_chain_and_two_losses_daily(self):
        self.start(1)
        for n in range(5):
            s=self.step(1)
            self.assertEqual(s["status"],"paired")
            self.assertEqual(s["pair"]["prop"]["intent"]["tp"],480+120*n)
            self.mt[1,"prop"].exit(4,-120)
            s=self.step(1)
            if n==4:
                self.assertEqual((s["status"],s["count"]),("ended",5))
            elif n in (1,3):
                self.assertEqual(s["status"],"day_limit")
                self.now+=86400
                from datetime import date,timedelta
                self.lab.next_day(1,(date.fromisoformat(DAY)+timedelta(days=(n+1)//2)).isoformat())
            self.now+=60

    def test_partial_never_replays(self):
        self.start(1)
        self.mt[1,"prop"].problem="partial"
        self.assertEqual(self.step(1)["status"],"review")
        self.step(1)
        self.assertEqual(len(self.mt[1,"prop"].sent),1)
        self.assertFalse(self.mt[1,"personal"].sent)

    def test_duplicate_accounts_cannot_run_two_phases(self):
        self.lab.register(2,"prop","101","MetaQuotes-Demo","fake")
        self.start(1)
        with self.assertRaises(ValueError):
            self.lab.start(2,self.cfg,DAY)

    def test_open_manual_trial_blocks_every_phase(self):
        s=self.lab.load(1)
        s["trial"]={"state":"paired"}
        self.lab.save(1,s)
        for i in (1,2,3):
            with self.assertRaises(ValueError):
                self.lab.start(i,self.cfg,DAY)

    def test_real_broker_mode_rejected_before_send(self):
        self.mt[1,"prop"].a.trade_mode=2
        with self.assertRaises(ValueError):
            self.lab.start(1,self.cfg,DAY)
        self.assertFalse(any(mt.sent for mt in self.mt.values()))

    def test_runtime_requires_identity_and_unique_slot(self):
        c=dict(login="101",server="MetaQuotes-Demo",password="fake")
        pins={"DEMO_PROP_SHA":hashlib.sha256(b"101").hexdigest(),
              "MT5_1_PROP":r"C:\Prop\terminal64.exe",
              "MT5_2_PROP":r"C:\Prop\terminal64.exe"}
        with patch.dict(os.environ,pins),patch("lab.chain.terminal_count",return_value=1):
            with self.assertRaises(ValueError):
                transport(1,"prop",c,"ready",{"symbol":"XAUUSD"})

    def test_forms_for_all_three_phases(self):
        client=create(self.lab,"fixture").test_client()
        for i in (1,2,3):
            page=client.get(f"/phase/{i}",base_url="http://127.0.0.1:8792",
                            auth=("operator","fixture")).text
            self.assertIn("شروع فاز و ارسال خودکار سفارش",page)
            self.assertNotIn("name=personal_sl",page)
            self.assertNotIn("name=personal_tp",page)

    def test_simulator_defaults_and_automatic_day_rollover(self):
        for i,volume in ((1,.1),(2,.18),(3,.27)):
            self.lab.start_auto(i)
            s=self.lab.load(i)
            self.assertEqual(s["settings"]["prop"]["volume"],.8)
            self.assertEqual(s["settings"]["prop"]["sl"],120)
            self.assertEqual(s["settings"]["personal"]["volume"],volume)
            self.assertEqual(s["day"],"1970-01-01")
        self.now=600
        for n in (1,2):
            s=self.step(1)
            self.assertEqual(s["status"],"paired")
            self.mt[1,"prop"].exit(4,-120)
            s=self.step(1)
            self.now+=60
        self.assertEqual(s["status"],"day_limit")
        self.assertEqual(self.lab.public(1)["path"],"LL")
        self.lab.step(1)
        self.assertEqual(self.lab.load(1)["status"],"day_limit")
        self.now+=86400
        self.lab.step(1)
        s=self.lab.load(1)
        self.assertEqual((s["status"],s["losses"],s["day"]),("armed",0,"1970-01-02"))
        self.now+=60
        s=self.step(1)
        self.assertEqual(s["status"],"paired")
        self.assertEqual(s["pair"]["prop"]["intent"]["tp"],720)

    def test_preflight_failure_count_and_safe_reconciliation(self):
        self.lab.start_auto(1)
        self.mt[1,"personal"].problem="check"
        self.now=600
        s=self.step(1)
        self.assertEqual((s["status"],s["count"]),("review",0))
        self.assertEqual(s["preflights"]["personal"]["stage"],"ORDER_CHECK")
        self.assertEqual(s["preflights"]["personal"]["retcode"],1)
        self.assertFalse(any(mt.sent for mt in self.mt.values()))
        self.lab.reconcile(1)
        self.lab.reconcile(1,release=True)
        self.assertEqual(self.lab.load(1)["status"],"setup")

    def test_auto_form_and_overview_waiting_state(self):
        self.lab.start_auto(1)
        s=self.lab.load(1)
        s.update(status="day_limit",losses=2)
        self.lab.save(1,s)
        client=create(self.lab,"fixture").test_client()
        args=dict(base_url="http://127.0.0.1:8792",auth=("operator","fixture"))
        overview=client.get("/",**args).text
        self.assertIn("پس از تغییر روز بروکر",overview)
        page=client.get("/phase/2",**args).text
        self.assertNotIn("name=day",page)
        self.assertNotIn("name=prop_volume",page)
        self.assertNotIn("name=prop_sl",page)

    def test_review_reconnects_after_restart_without_replay(self):
        self.lab.start_auto(1)
        self.mt[1,"personal"].problem="check"
        self.now=600
        s=self.step(1)
        s["count"]=1
        self.lab.save(1,s)
        lab=Chain(self.path,self.key,transport=self.call,clock=lambda:self.now)
        self.addCleanup(lab.db.close)
        self.calls.clear()
        lab.step(1)
        s=lab.load(1)
        self.assertTrue(s["inspection"]["empty"])
        self.assertEqual((s["status"],s["count"]),("review",0))
        self.assertTrue(all(q["connected"] for q in s["quotes"].values()))
        self.assertEqual([x[2] for x in self.calls],["snapshot","inspect"]*2)
        lab.step(1)
        self.assertEqual(len(self.calls),4)

    def test_disconnected_inspection_never_releases(self):
        from lab.broker import ProbeFailure
        s=self.lab.load(1)
        s.update(status="review",inspection={"empty":True})
        self.lab.save(1,s)
        def fail(i,r,c,op,p):
            if r=="personal":
                raise ProbeFailure("MT5_INIT -10005")
            return self.call(i,r,c,op,p)
        self.lab.transport=fail
        self.lab.reconcile(1,release=True)
        s=self.lab.load(1)
        self.assertEqual(s["status"],"review")
        self.assertEqual(s["inspection"]["accounts"]["personal"]["diagnostic"],"MT5_INIT -10005")

    def test_installed_review_form_can_bootstrap_sessions(self):
        import re
        s=self.lab.load(1)
        s.update(status="review",reason="review: personal check",quotes={})
        self.lab.save(1,s)
        client=create(self.lab,"fixture").test_client()
        origin="http://127.0.0.1:8792"
        args=dict(base_url=origin,auth=("operator","fixture"))
        page=client.get("/phase/1",**args).text
        token=re.search(r'name=csrf value="([^"]+)"',page)[1]
        for role in ("prop","personal"):
            self.assertEqual(client.post("/phase/1",headers={"Origin":origin},
                             data=dict(action="test",role=role,csrf=token),**args).status_code,303)
        self.assertEqual(self.lab.load(1)["status"],"review")
        self.assertEqual(len(self.lab.load(1)["quotes"]),2)

    def test_delayed_candle_at_minute_boundary(self):
        from lab.immediate import build
        from datetime import datetime, timezone
        self.start(1)
        rows=[dict(openTime=datetime.fromtimestamp(t,timezone.utc).isoformat(),
                   isOpen=False,open=10,close=10,low=9,high=11) for t in (360,420,480)]
        self.lab.step(1,lambda:build(rows,self.now))
        s=self.lab.load(1)
        self.assertEqual((s["status"],s["count"],s["feed_wait"]["code"]),("armed",0,"M1_PENDING"))
        self.assertFalse(any(m.sent for m in self.mt.values()))
        self.now+=4
        self.lab.step(1,lambda:payload(600))
        self.assertEqual(self.lab.load(1)["status"],"paired")
        self.assertNotIn("feed_wait",self.lab.load(1))

    def test_feed_timeout_backoff_and_invalid_data(self):
        self.start(1)
        def timeout():
            raise TimeoutError()
        self.lab.step(1,timeout)
        self.lab.step(1,lambda:self.fail("early retry"))
        self.assertEqual(self.lab.load(1)["feed_wait"]["code"],"NETWORK")
        self.now+=5
        self.lab.step(1,lambda:{"strategy":"bad"})
        self.assertEqual(self.lab.load(1)["status"],"review")
        self.assertFalse(any(m.sent for m in self.mt.values()))

    def test_margin_rejection_before_arming(self):
        from types import SimpleNamespace
        personal=self.mt[1,"personal"]
        personal.a.margin_free=191.75
        personal.order_check=lambda req: SimpleNamespace(retcode=10019)
        self.lab.start_auto(1)
        s=self.lab.load(1)
        self.assertEqual((s["status"],s["count"]),("setup",0))
        rows=s["margin_report"]["rows"]
        self.assertEqual(len(rows),4)
        self.assertEqual(rows[-1]["retcode"],10019)
        self.assertEqual(rows[-1]["deficit"],8.25)
        self.assertFalse(any(mt.sent for mt in self.mt.values()))

    def test_margin_reconnects_before_spec_and_identifies_role(self):
        from lab.broker import ProbeFailure
        def call(i,r,c,op,p):
            if r=="personal":
                raise ProbeFailure("DEMO_PIN_MISMATCH")
            return self.call(i,r,c,op,p)
        self.calls.clear()
        self.lab.transport=call
        self.assertFalse(self.lab.check_margin(1))
        self.assertEqual([x[2] for x in self.calls],["snapshot","spec","check","check"])
        row=self.lab.load(1)["margin_report"]["rows"][-1]
        self.assertEqual((row["role"],row["stage"],row["diagnostic"]),
                         ("personal","SESSION","DEMO_PIN_MISMATCH"))
        self.assertFalse(any(m.sent for m in self.mt.values()))

    def test_automatic_readiness_and_fresh_target(self):
        s=self.lab.load(1)
        s.update(base=100,target=108)
        self.lab.save(1,s)
        self.lab.step(1)
        page=self.lab.public(1)
        self.assertEqual(page["preview"]["goal"],6480)
        self.assertNotIn("target",page)
        self.assertTrue(page["margin_report"]["ok"])
        self.assertEqual(page["status"],"setup")
        self.assertFalse(any(m.sent for m in self.mt.values()))
        self.lab.register(1,"personal","999","MetaQuotes-Demo","fake")
        self.assertNotIn("margin_report",self.lab.public(1))

    def stopped_before_confirmation(self):
        mt = self.mt[1,"prop"]
        original = mt.history_deals_get
        def history(position=None, ticket=None):
            if ticket is not None:
                return tuple(d for d in mt.history if getattr(d,"order",None) == ticket)
            return original(position)
        mt.history_deals_get = history
        def stop():
            mt.history[0].type = mt.pos.type
            mt.exit(mt.DEAL_REASON_SL,-120)
            mt.history[0].time_msc = mt.history[1].time_msc - 5
            mt.history[1].type = 1 - mt.history[0].type
        mt.after = stop
        self.start(1)
        self.step(1)
        self.assertEqual(self.lab.load(1)["status"],"review")
        return mt

    def test_exact_closed_entry_recovered_once_and_resume_keeps_loss(self):
        mt = self.stopped_before_confirmation()
        for _ in range(2):
            self.lab.reconcile(1)
        s = self.lab.load(1)
        self.assertEqual((s["pnl"],s["day_pnl"],s["losses"],s["count"]),(-120,-120,1,1))
        self.assertEqual(len(s["closed"]),1)
        self.assertTrue(s["closed"][0]["incomplete"])
        self.assertEqual(s["closed"][0]["personal"]["result"],"not_sent")
        self.assertEqual(s["status"],"review")
        self.assertFalse(self.mt[1,"personal"].sent)
        self.assertEqual(len(mt.sent),1)
        self.lab.resume_reconciled(1)
        s = self.lab.load(1)
        self.assertEqual((s["status"],s["losses"],s["count"]),("armed",1,1))
        self.assertEqual(self.lab.public(1)["required_tp"],600)

    def test_recovery_rejects_wrong_deal_identity(self):
        mt = self.stopped_before_confirmation()
        mt.history[0].magic = 0
        self.lab.reconcile(1)
        s = self.lab.load(1)
        self.assertFalse(s.get("closed"))
        self.assertTrue(s["pair"])
        with self.assertRaises(ValueError):
            self.lab.resume_reconciled(1)
        self.assertEqual(len(mt.sent),1)
        self.assertFalse(self.mt[1,"personal"].sent)

    def test_prepare_failure_blocks_before_checks_and_orders(self):
        self.lab.prepare_terminal = lambda *args: dict(error="EXPECTED_FLAT_ACCOUNTS")
        self.assertFalse(self.lab.check_margin(1))
        self.assertEqual(self.lab.load(1)["margin_report"]["rows"][0]["stage"],"PERMISSIONS")
        self.assertFalse(any(m.sent for m in self.mt.values()))

    def reboot(self):
        self.lab = Chain(self.path,self.key,transport=self.call,clock=lambda:self.now)
        self.addCleanup(self.lab.db.close)

    def test_restart_active(self):
        self.start(1)
        self.reboot()
        self.assertEqual(self.step(1)["status"],"review")
        self.assertFalse(any(mt.sent for mt in self.mt.values()))

    def test_restart_pair_exit_only(self):
        self.start(1)
        self.assertEqual(self.step(1)["status"],"paired")
        self.reboot()
        self.assertTrue(self.step(1)["exit_only"])
        self.mt[1,"prop"].exit(4,-120)
        s = self.step(1)
        self.assertEqual((s["status"],s["losses"],s["pnl"]),("review",1,-120))
        self.reboot()
        self.step(1)
        self.assertEqual([len(self.mt[1,r].sent) for r in ("prop","personal")],[1,2])

    def test_restart_after_personal_guard_keeps_monitoring_prop(self):
        self.start(1)
        self.step(1)
        self.mt[1,"personal"].exit(4,-485)
        self.assertEqual(self.step(1)["status"],"paired")
        self.reboot()
        self.assertEqual(self.step(1)["status"],"paired")
        self.mt[1,"prop"].exit(5,480)
        s = self.step(1)
        self.assertEqual(s["status"],"review")
        self.assertEqual(len(s["closed"]),1)
        self.assertEqual([len(self.mt[1,r].sent) for r in ("prop","personal")],[1,1])

    def test_guard_status_is_visible_in_panel(self):
        self.start(1)
        s = self.step(1)
        self.assertGreater(s["pair"]["personal"]["receipt"]["stop_price"],0)
        client = create(self.lab,"operator-token").test_client()
        page = client.get("/phase/1",base_url="http://127.0.0.1:8792",
                          auth=("operator","operator-token"))
        self.assertEqual(page.status_code,200)
        self.assertIn("SL بروکر",page.text)
        self.assertIn("ثبت SL تأیید شد",page.text)

    def test_restart_pending_never_replay(self):
        self.start(1)
        s = self.lab.load(1)
        s.update(status="prop_pending",count=1,pair={"prop":{"intent":{}}})
        self.lab.save(1,s)
        self.reboot()
        self.assertEqual(self.step(1)["status"],"review")
        self.lab.reconcile(1,release=True)
        self.assertEqual(self.lab.load(1)["status"],"review")
        self.assertFalse(any(mt.sent for mt in self.mt.values()))

    def test_demo8_recovery_and_overview(self):
        mt = self.stopped_before_confirmation()
        s = self.lab.load(1)
        ack = s["pair"]["prop"]["open"]
        for k in list(ack):
            if k not in ("code","order_id","deal","position","volume"):
                del ack[k]
        self.assertNotEqual(ack["deal"],ack["order_id"])
        s.update(base=6049.07,target=6533.0,personal_base=200)
        s["pair"]["prop"]["intent"]["balance"] = 6049.07
        mt.a.balance = 5929.07
        self.mt[1,"personal"].a.balance = 200
        self.lab.save(1,s)
        self.reboot()
        self.lab.reconcile(1)
        self.reboot()
        self.lab.reconcile(1)
        s=self.lab.public(1)
        self.assertEqual((s["path"],s["required_tp"],s["losses"],s["count"]),("L",603.93,1,1))
        client=create(self.lab,"fixture").test_client()
        for url in ("/","/phase/1"):
            page=client.get(url,base_url="http://127.0.0.1:8792",auth=("operator","fixture"))
            self.assertEqual(page.status_code,200)
            self.assertIn("603.93",page.text)
            self.assertEqual("chain_resume" in page.text, url!="/")
        self.assertFalse(self.mt[1,"personal"].sent)

    def test_conflicting_exit_never_accounted(self):
        mt = self.stopped_before_confirmation()
        mt.history[-1].type = mt.history[0].type
        self.lab.reconcile(1)
        self.assertFalse(self.lab.load(1).get("closed"))

    def test_binding_failure_keeps_previous(self):
        self.lab.transport = transport
        with patch.object(self.lab,"bind",side_effect=TimeoutError()):
            self.lab.register(2,"personal","999","MetaQuotes-Demo","test")
        s=self.lab.load(2)
        self.assertEqual(s["accounts"]["personal"]["login"],"202")
        self.assertTrue(s["binding_error"])
        with self.assertRaises(ValueError):
            self.lab.start_auto(2)

    def test_restart_after_loss_resume_keeps_target(self):
        self.start(1)
        self.step(1)
        self.mt[1,"prop"].exit(4,-120)
        self.assertEqual(self.step(1)["status"],"armed")
        self.reboot()
        self.assertEqual(self.step(1)["status"],"review")
        self.lab.resume_reconciled(1)
        self.assertEqual(self.lab.public(1)["required_tp"],600)
        self.assertEqual(self.step(1)["count"],1)
        self.assertEqual(len(self.mt[1,"prop"].sent),1)

    def test_missing_history_no_reset(self):
        mt = self.stopped_before_confirmation()
        mt.history_deals_get = lambda *args, **kwargs: ()
        mt.a.balance += 1
        self.lab.reconcile(1,release=True)
        s=self.lab.load(1)
        self.assertEqual(s["recovery_error"],"ORDER_HISTORY_MISSING")
        self.assertEqual(s["status"],"review")
        self.assertEqual(s["count"],1)
        self.assertTrue(s["pair"])

    def test_bind_worker_checks_session_and_exposure(self):
        import runpy,sys
        mt=self.mt[2,"prop"]
        mt.t.path=r"C:\Phase2Prop"
        with patch.dict(sys.modules,MetaTrader5=mt):
            bind=runpy.run_path(str(Path(__file__).resolve().parents[1]/"lab/bind_demo.py"))["run"]
        attempts=[]
        def login(number,**kwargs):
            attempts.append(number)
            mt.a.login=number
            return True
        mt.login=login
        old=hashlib.sha256(b"201").hexdigest()
        c=dict(login="333",server="MetaQuotes-Demo",password="test")
        path=mt.t.path+r"\terminal64.exe"
        mt.pos=object()
        self.assertEqual(bind(path,old,c,True),"EXPOSURE_OR_UNKNOWN")
        self.assertFalse(attempts)
        mt.pos=None
        self.assertEqual(bind(path,old,c,True),"OK")
        self.assertEqual(attempts,[333])
        self.assertFalse(mt.sent)

    def test_recover_from_bounded_history_when_filters_are_empty(self):
        mt = self.stopped_before_confirmation()
        mt.history_deals_get = lambda *window, **filters: tuple(mt.history) if window else ()
        self.lab.reconcile(1)
        s = self.lab.load(1)
        self.assertEqual((s["pnl"],s["losses"],s["status"]),(-120,1,"review"))
        self.assertEqual(len(mt.sent),1)
        self.assertFalse(self.mt[1,"personal"].sent)

    def test_automatic_debit_recovery_and_explicit_start(self):
        mt = self.stopped_before_confirmation()
        mt.history_deals_get = lambda *args, **kwargs: ()
        self.lab.reconcile(1)
        self.lab.reconcile(1)
        s = self.lab.load(1)
        self.assertEqual((s["status"], s["count"], s["losses"], s["pnl"]), ("review", 1, 1, -120))
        self.assertTrue(s["closed"][0]["operator_adjustment"])
        self.assertEqual(len(s["closed"]), 1)
        self.lab.resume_reconciled(1)
        self.assertEqual(self.lab.load(1)["status"], "armed")
        self.assertEqual(len(mt.sent), 1)
        self.assertFalse(self.mt[1,"personal"].sent)

    def test_fresh_start_archives_review_and_reads_new_balance(self):
        mt = self.stopped_before_confirmation()
        mt.history_deals_get = lambda *a, **k: ()
        mt.a.balance = 6100
        self.lab.start_fresh_after_review(1)
        s = self.lab.load(1)
        self.assertEqual((s["status"], s["base"], s["target"], s["count"]),
                         ("armed", 6100, 6588, 0))
        self.assertEqual(s["archives"][0]["count"], 1)
        self.assertTrue(s["archives"][0]["pair"])
        self.assertEqual(len(mt.sent), 1)

    def test_fresh_start_keeps_risk_limit(self):
        mt = self.stopped_before_confirmation()
        mt.a.balance = 5900
        self.lab.start_fresh_after_review(1)
        s = self.lab.load(1)
        self.assertEqual(s["status"], "armed")
        self.assertEqual(s["settings"]["prop"]["volume"], .78)
        self.assertEqual(s["settings"]["prop"]["sl"], 117)
        self.assertEqual(s["margin_report"]["prop_volume"], .78)
        self.assertEqual(len(s["archives"]), 1)
        self.assertEqual(len(mt.sent), 1)

    def test_reset_completed_phases_and_replace_phase_two_account(self):
        for i, status in enumerate(("passed", "ended", "exhausted"), 1):
            s = self.lab.load(i)
            s.update(status=status, count=3)
            self.lab.save(i, s)
            self.lab.reset_phase(i)
            s = self.lab.load(i)
            self.assertEqual((s["status"], s["count"]), ("setup", 0))
            self.assertEqual(s["archives"][-1]["count"], 3)
        self.lab.register(2, "personal", "999", "MetaQuotes-Demo", "fake")
        self.assertEqual(self.lab.load(2)["accounts"]["personal"]["login"], "999")
        self.assertFalse(any(mt.sent for mt in self.mt.values()))

    def test_reset_rejects_unverified_account(self):
        s = self.lab.load(2)
        s.update(status="ended", count=3)
        self.lab.save(2, s)
        self.mt[2, "personal"].a.login = 999
        with self.assertRaises(ValueError):
            self.lab.reset_phase(2)
        self.assertEqual(self.lab.load(2)["count"], 3)

    def test_phase_result_and_restart_are_visible_in_both_dashboards(self):
        token = "operator-token"
        client = create(self.lab, token).test_client()
        origin = "http://127.0.0.1:8792"
        opt = dict(base_url=origin, auth=("operator", token))
        for status, label in (("passed", "حساب پراپ پاس شد"), ("ended", "(Fail)")):
            s = self.lab.load(1)
            s["status"] = status
            self.lab.save(1, s)
            for path in ("/", "/phase/1"):
                page = client.get(path, **opt)
                self.assertIn(label, page.text)
                self.assertIn("<bdi>101</bdi>", page.text)
                self.assertIn("<bdi>102</bdi>", page.text)
                self.assertIn("شروع مجدد فاز 1", page.text)
                self.assertEqual("رفتن به فاز 2" in page.text, status == "passed")
        import re
        csrf = re.search('name=csrf value="([^"]+)', client.get("/", **opt).text)[1]
        response = client.post("/phase/1", **opt, headers={"Origin": origin},
                               data=dict(csrf=csrf, action="chain_reset", confirm="demo"))
        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.lab.load(1)["status"], "setup")

    def test_overview_registration_and_registered_phase_selection(self):
        import re
        token = "operator-token"
        origin = "http://127.0.0.1:8792"
        opt = dict(base_url=origin, auth=("operator", token))
        client = create(self.lab, token).test_client()
        overview = client.get("/", **opt)
        self.assertIn("تست اتصال شخصی", overview.text)
        self.assertIn('name=password', overview.text)
        csrf = re.search('name=csrf value="([^"]+)', overview.text)[1]
        phase = client.get("/phase/2", **opt)
        self.assertIn('value="102"', phase.text)
        self.assertNotIn('name=password', phase.text)
        def submit(action, **fields):
            return client.post("/phase/2", **opt, headers={"Origin": origin},
                               data=dict(csrf=csrf, action=action, role="personal", **fields))
        self.assertEqual(submit("chain_select", login="999").status_code, 400)
        self.assertEqual(submit("chain_test_account").status_code, 303)
        self.assertTrue(self.lab.load(2)["quotes"]["personal"]["connected"])
        self.assertEqual(submit("chain_select", login="102").status_code, 303)
        self.assertEqual(self.lab.load(2)["accounts"]["personal"]["login"], "102")
        self.assertFalse(any(mt.sent for mt in self.mt.values()))

    def test_new_dashboard_database_has_no_legacy_data(self):
        old = self.lab.load(1)
        old["status"] = "passed"
        self.lab.save(1, old)
        clean = Chain(self.path.with_name("dashboard.sqlite"), self.key, transport=self.call)
        self.addCleanup(clean.db.close)
        token = "operator-token"
        page = create(clean, token).test_client().get(
            "/", base_url="http://127.0.0.1:8792", auth=("operator", token))
        self.assertIn("داشبورد جدید", page.text)
        self.assertNotIn("حساب پراپ پاس شد", page.text)
        for i in (1, 2, 3):
            state = clean.load(i)
            self.assertEqual((state["status"], state["accounts"], state["count"]), ("setup", {}, 0))
        self.assertEqual(self.lab.load(1)["status"], "passed")

    def test_phase_one_pin_mismatch_preserves_registered_account(self):
        self.lab.transport = transport
        pin = hashlib.sha256(b"101").hexdigest()
        with patch.dict(os.environ, {"DEMO_PROP_SHA": pin}), patch.object(self.lab, "bind") as bind:
            self.lab.register(1, "prop", "999", "MetaQuotes-Demo", "fake")
        bind.assert_not_called()
        s = self.lab.load(1)
        self.assertEqual(s["accounts"]["prop"]["login"], "101")
        self.assertEqual(s["binding_error"]["code"], "DEMO_PIN_MISMATCH")
