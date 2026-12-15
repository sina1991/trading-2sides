import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from cryptography.fernet import Fernet
from lab.monitor import Monitor
from lab.app import create


class MonitorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "lab.db"
        self.key = Fernet.generate_key()
        self.open_db()
        for role, login in (("prop", "11"), ("personal", "22")):
            self.m.register(1, role, login, "Broker", "mock")
        self.count = patch("lab.monitor.terminal_count", return_value=1).start()
        self.call = patch("lab.probe.call", side_effect=self.snapshot).start()
        self.addCleanup(patch.stopall)

    def open_db(self):
        self.m = Monitor(self.path, self.key)
        self.addCleanup(self.m.db.close)

    def snapshot(self, i, role, c, op, params):
        if i != 1 or op != "probe":
            raise AssertionError
        return dict(connected=True, login=c["login"], server=c["server"],
                    currency="USD", balance=6000 if role == "prop" else 200, equity=150)

    def toggle(self, on=True):
        self.m.toggle(1, on, self.m.public(1)["ticket"])

    def wait(self):
        for _ in range(300):
            if not self.m.public(1)["polling"]:
                return
            time.sleep(.01)
        self.fail("poll stalled")

    def test_explicit_and_restart(self):
        self.m.step(1)
        self.call.assert_not_called()
        self.toggle()
        self.m.db.close()
        self.open_db()
        self.count.return_value = 0
        self.m.step(2)
        self.m.step(3)
        self.m.step(1)
        self.wait()
        self.assertEqual(self.call.call_count, 2)
        self.assertTrue(all("password" in c.args[2] for c in self.call.call_args_list))
        self.assertEqual(self.m.public(1)["status"], "setup")
        self.assertEqual(self.m.public(1)["count"], 0)
        self.assertEqual(self.m.public(1)["quotes"]["prop"]["balance"], 6000)
        self.m.step(1)
        self.assertEqual(self.call.call_count, 2)
        self.toggle(False)
        self.m.db.close()
        self.open_db()
        self.m.step(1)
        self.assertEqual(self.call.call_count, 2)

    def test_concurrent_merge_and_no_stale_write(self):
        release, entered = threading.Event(), threading.Event()

        def hang(i, role, *args):
            if role == "prop":
                entered.set()
                release.wait(3)
            return self.snapshot(i, role, *args)

        self.call.side_effect = hang
        self.toggle()
        self.m.step(1)
        self.assertTrue(entered.wait(1))
        for _ in range(100):
            if "personal" in self.m.public(1)["quotes"]:
                break
            time.sleep(.01)
        self.assertEqual(self.m.public(1)["quotes"]["personal"]["balance"], 200)
        self.m.step(1)
        self.assertEqual(self.call.call_count, 2)
        self.assertTrue(all("password" not in c.args[2] for c in self.call.call_args_list))
        with self.assertRaises(ValueError):
            self.m.register(1,"prop","30","Broker","mock")
        self.toggle(False)
        release.set()
        self.wait()
        self.assertFalse(self.m.public(1)["quotes"])

    def test_identity_hold(self):
        self.toggle()
        self.call.return_value = {"failure":"IDENTITY_MISMATCH"}
        self.call.side_effect = None
        self.m.step(1)
        self.wait()
        self.m.db.close()
        self.open_db()
        self.m.step(1)
        self.assertEqual(self.call.call_count, 2)
        self.assertEqual(len(self.m.public(1)["monitor_holds"]), 2)

    def test_duplicate(self):
        self.toggle()
        self.count.return_value = 2
        self.m.step(1)
        self.wait()
        self.call.assert_not_called()
        self.assertEqual(self.m.public(1)["monitor_holds"]["personal"], "DUPLICATE_TERMINAL")

    def test_reconnect(self):
        self.toggle()
        self.call.side_effect = OSError()
        self.m.step(1)
        self.wait()
        self.assertFalse(self.m.public(1)["quotes"]["prop"]["connected"])
        self.call.side_effect = self.snapshot
        self.m.due.clear()
        self.m.step(1)
        self.wait()
        self.assertTrue(self.m.public(1)["quotes"]["prop"]["connected"])
        self.assertEqual(self.m.public(1)["quotes"]["personal"]["samples"],1)

    def test_dashboard(self):
        self.toggle()
        self.m.step(1)
        self.wait()
        client = create(self.m, "fixture").test_client()
        args = dict(base_url="http://127.0.0.1:8792",auth=("operator","fixture"))
        page = client.get("/phase/1", **args)
        self.assertIn("6000.00 USD", page.text)
        self.assertIn("200.00 USD", page.text)
        self.assertIn("monitor_off", page.text)
        self.assertNotIn("name=password", page.text)
        self.assertNotIn("name=execute", page.text)
        self.assertNotIn("monitor_off",client.get("/phase/2", **args).text)

    @patch("lab.monitor.later",return_value=True)
    def test_update(self, later):
        self.toggle()
        self.call.side_effect = None
        self.call.return_value = {"failure":"INIT","code":-10005}
        self.m.step(1)
        self.wait()
        self.assertEqual(later.call_count,2)
        self.assertEqual(self.m.public(1)["quotes"]["prop"]["diagnostic"],"LIVEUPDATE_DEFERRED")

    def test_enrollment_http_and_health(self):
        import re, runpy
        client = create(self.m, "fixture").test_client()
        args = dict(base_url="http://127.0.0.1:8792",auth=("operator","fixture"))
        page = client.get("/phase/1", **args)
        form = dict(action="monitor_on",ticket=self.m.public(1)["ticket"],
                    csrf=re.search('name=csrf value="([^"]+)',page.text)[1])
        self.assertEqual(client.post("/phase/1",data=form,**args).status_code,403)
        args["headers"]={"Origin":args["base_url"]}
        self.assertEqual(client.post("/phase/1",data=form,**args).status_code,303)
        for _ in range(3):
            self.m.due.clear()
            self.m.step(1)
            self.wait()
        parser = runpy.run_path("scripts/check-monitor.py")["Samples"]()
        parser.feed(client.get("/phase/1",**args).text)
        self.assertEqual({k:v[0] for k,v in parser.values.items()}, {"prop":3,"personal":3})
        form.update(action="start",execute="broker")
        self.assertEqual(client.post("/phase/1",data=form,**args).status_code,403)

    def test_three_phase_accounts_polling_and_isolation(self):
        def read(i, role, c, op, params):
            return dict(connected=True, login=c["login"], server=c["server"],
                        currency="USD", balance=i*1000, equity=i*1000-1)
        self.call.side_effect = read
        for i in (2,3):
            for role,n in (("prop",1),("personal",2)):
                self.m.register(i,role,str(i*100+n),"Broker","mock")
        for i in (1,2,3):
            self.m.toggle(i,True,self.m.public(i)["ticket"])
            self.m.step(i)
            for _ in range(300):
                if not self.m.public(i)["polling"]:
                    break
                time.sleep(.01)
            self.assertEqual(self.m.public(i)["quotes"]["prop"]["balance"],i*1000)
        self.m.toggle(2,False,self.m.public(2)["ticket"])
        self.assertTrue(self.m.public(1)["monitoring"])
        self.assertTrue(self.m.public(3)["monitoring"])
        client=create(self.m,"fixture").test_client()
        args=dict(base_url="http://127.0.0.1:8792",auth=("operator","fixture"))
        overview=client.get("/",**args).text
        for i in (1,3):
            self.assertIn(f"{i*1000:.2f} USD",overview)
            self.assertIn(f"/phase/{i}",overview)
        page=client.get("/phase/2",**args).text
        self.assertIn("name=password",page)
        self.assertIn("monitor_on",page)
        self.assertNotIn("Test BUY",page)

    def test_phase_toggle_does_not_discard_other_phase_read(self):
        # A phase-two settings update must not cancel an in-flight phase-one read.
        for role,n in (("prop",21),("personal",22)):
            self.m.register(2,role,str(n),"Broker","mock")
        self.toggle()
        entered,release=threading.Event(),threading.Event()
        def delayed(*args):
            entered.set()
            release.wait(2)
            return self.snapshot(*args)
        self.call.side_effect=delayed
        self.m.step(1)
        self.assertTrue(entered.wait(1))
        self.m.toggle(2,True,self.m.public(2)["ticket"])
        release.set()
        self.wait()
        self.assertTrue(self.m.public(1)["quotes"]["prop"]["connected"])
