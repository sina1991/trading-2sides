"""End-to-end host tests using fake terminals and the real FILE_COMMON protocol."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import test_chain
from test_lab import DAY, payload
from lab.ea_chain import EAChain
from lab.ea_sync import Mailbox, fingerprint
from lab.phase_policy import settings


class EATests(unittest.TestCase):
    def setUp(self):
        test_chain.ChainTests.setUp(self)
        self.box = Mailbox(self.tmp.name, lambda: self.now)
        self.lab = EAChain(self.path, self.key, transport=self.call, clock=lambda: self.now,
                           source=lambda: payload(self.now), mailbox=self.box)
        self.addCleanup(self.lab.db.close)
        self.mode = "ok"
        for i in (1, 2, 3):
            for r in ("prop","personal"):
                self.lab.test(i,r)
            self.heartbeats(i)
        sleeper = patch("lab.ea_sync.time.sleep", side_effect=self.respond)
        sleeper.start()
        self.addCleanup(sleeper.stop)

    def heartbeats(self, i):
        for r in ("prop", "personal"):
            f = self.box.file(i, r)
            f.write_text("TS15|" + fingerprint(str(self.mt[i,r].a.login)) + "|READY")
            os.utime(f, (self.now, self.now))

    def arm(self, i=1):
        self.heartbeats(i)
        self.lab.start(i, settings(i, 120), DAY)
        self.now += 60 - self.now % 60
        self.heartbeats(i)

    def respond(self, delay):
        i = self.current
        fields = self.box.read(i, "cmd")
        if not fields or self.box.file(i, "ack").exists():
            return
        self.assertEqual(len(fields), 16)
        self.assertNotIn("fake", fields)
        self.assertEqual(fields[2], fingerprint(str(self.mt[i,"prop"].a.login)))
        self.assertEqual(fields[3], fingerprint(str(self.mt[i,"personal"].a.login)))
        self.assertEqual(int(fields[5]), self.mt[i,"prop"].pos.identifier)
        self.assertEqual(int(fields[15]), self.now+3)
        if self.mode == "reject":
            self.box.file(i, "ack").write_text(fields[1]+"|REVIEW|10006")
            return
        side = "BUY" if fields[8] == "SELL" else "SELL"
        mt = self.mt[i,"personal"]
        a = mt.order_send(dict(type=int(side=="SELL"), volume=float(fields[12]),
                               symbol="XAUUSD", magic=20301991, comment=f"{i}:{self.now}:personal"))
        row = [fields[1], "FILLED", mt.pos.identifier, a.order, a.deal, a.volume, a.price,
               mt.pos.time_msc, 12, 19, side]
        if self.mode == "conflict":
            row[-1] = fields[8]
        self.box.file(i,"ack").write_text("|".join(map(str,row)))

    def step(self, i=1, side="bull"):
        self.current = i
        self.lab.step(i, lambda: payload(self.now,side))
        return self.lab.load(i)

    def test_both_directions_all_slots_and_early_ea_exit(self):
        for i, side in ((1,"bull"),(2,"bear"),(3,"bull")):
            self.arm(i)
            s = self.step(i, side)
            self.assertEqual(s["status"], "paired", s.get("reason"))
            self.assertEqual(s["pair"]["personal"]["open"]["ipc_ms"],19)
            prop, personal = self.mt[i,"prop"], self.mt[i,"personal"]
            self.assertNotEqual(prop.pos.type, personal.pos.type)
            self.assertEqual(personal.pos.volume, (.1,.18,.27)[i-1])
            self.assertEqual((personal.pos.sl,personal.pos.tp),(0,0))
            prop.exit(5,(480,300,360)[i-1])
            personal.exit(99,-50)
            self.assertEqual(self.step(i)["status"], "passed")
        self.assertFalse(any(r=="personal" and op in ("open","close") for _,r,op in self.calls))

    def test_panel_reports_expired_heartbeat_without_order(self):
        self.now += 3
        self.lab.start_auto(1)
        s=self.lab.load(1)
        self.assertEqual(s["status"],"setup")
        self.assertEqual(s["margin_report"]["rows"][-1]["diagnostic"],"EA_OFFLINE")
        self.assertFalse(self.mt[1,"prop"].sent)

    def test_dead_heartbeat_before_start(self):
        self.now += 2
        with self.assertRaises(ValueError):
            self.lab.start(1, settings(1,120), DAY)
        self.assertEqual(self.lab.load(1)["status"],"setup")

    def test_identity_change_before_signal(self):
        self.arm()
        self.box.file(1,"personal").write_text("TS15|bad|READY")
        self.assertEqual(self.step()["status"],"review")
        self.assertFalse(self.mt[1,"prop"].sent)

    def test_partial_prop_no_command(self):
        self.arm()
        self.mt[1,"prop"].problem = "partial"
        self.assertEqual(self.step()["status"], "review")
        self.assertFalse(self.box.file(1,"cmd").exists())

    def test_conflicting_ack_stops(self):
        self.arm()
        self.mode="conflict"
        self.assertEqual(self.step()["status"],"review")
        self.assertEqual(len(self.mt[1,"personal"].sent),1)

    def test_reject_stops_without_python_retry(self):
        self.arm()
        self.mode="reject"
        self.assertEqual(self.step()["status"],"review")
        self.step()
        self.assertFalse(self.mt[1,"personal"].sent)
        self.assertEqual(len(self.mt[1,"prop"].sent),1)

    def test_uncertain_exit_never_falls_back_to_python(self):
        self.arm()
        self.assertEqual(self.step()["status"],"paired")
        self.mt[1,"prop"].exit(4,-120)
        self.assertEqual(self.step()["status"],"review")
        self.assertFalse(any(op=="close" for _,_,op in self.calls))

    def test_restart_after_pair_only_observes(self):
        self.arm()
        self.assertEqual(self.step()["status"],"paired")
        self.lab = EAChain(self.path,self.key,mailbox=self.box,transport=self.call,clock=lambda:self.now)
        self.addCleanup(self.lab.db.close)
        self.assertTrue(self.lab.load(1)["exit_only"])
        self.step()
        self.assertEqual(len(self.mt[1,"personal"].sent),1)
        self.assertEqual(len(self.mt[1,"prop"].sent),1)

    def test_public_view_masks_identity(self):
        view=self.lab.public(1)
        self.assertTrue(all(view["ea_health"].values()))
        self.assertNotIn("login",view["accounts"]["prop"])
        self.assertNotIn("password",view["accounts"]["personal"])

    def test_stale_ack_does_not_confirm_or_repeat(self):
        self.arm()
        self.box.file(1,"ack").write_text("old|FILLED")
        with patch("lab.ea_sync.time.monotonic",side_effect=[0,1,6]):
            self.assertEqual(self.step()["status"],"review")
        self.assertEqual(len(self.mt[1,"prop"].sent),1)
        self.assertFalse(self.mt[1,"personal"].sent)

    def test_close_report_requires_current_nonce(self):
        self.arm()
        self.step()
        nonce = self.box.read(1,"cmd")[1]
        self.box.file(1,"exit").write_text("previous|SENT|1|2")
        self.assertFalse(self.lab.public(1)["ea_exit"])
        self.box.file(1,"exit").write_text(nonce+"|SENT|13|21")
        self.assertEqual(self.lab.public(1)["ea_exit"],dict(relay=13,response=21))

    def test_early_close_between_two_reads(self):
        self.arm()
        self.step()
        def race(i,r,c,op,p):
            result = self.call(i,r,c,op,p)
            if r=="prop" and op=="status" and result["state"]=="open":
                self.mt[1,"prop"].exit(5,480)
                self.mt[1,"personal"].exit(99,-60)
            return result
        self.lab.transport=race
        self.assertEqual(self.step()["status"],"passed")
        self.assertFalse(any(op=="close" for _,_,op in self.calls))

    def test_insecure_directory_rejected(self):
        os.chmod(self.tmp.name,0o755)
        with self.assertRaises(ValueError):
            Mailbox(self.tmp.name)


class Decisions(unittest.TestCase):
    @unittest.skipUnless(shutil.which("g++"),"g++ required for portable MQL decision test")
    def test_actual_ea_decision_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = str(Path(tmp)/"decision")
            subprocess.run(["g++","-x","c++","-","-o",binary],check=True,input=b"""
#include "ea/Decision.mqh"
#include <cassert>
int main() {
 for(int n=0;n<256;n++) {
    bool ok=n&1, closed=n&2, live=n&4, fresh=n&8, flat=n&16, match=n&32, in=n&64, out=n&128;
    int a=Decide(ok,closed,live,fresh,flat,match,in,out);
    assert((a==1)==(ok && !closed && live && fresh && flat && !in && !out));
    assert((a==-1)==(ok && closed && match && in && !out));
 }
}
""")
            subprocess.run([binary],check=True)


class Staging(unittest.TestCase):
    def test_isolated_phase_default_relay_only(self):
        import runpy
        stage = runpy.run_path("scripts/stage-ea.py")["stage"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for role in ("Prop","Personal"):
                slot = root / "drive_c" / ("Phase2"+role)
                slot.mkdir(parents=True)
                (slot/"terminal64.exe").touch()
                (root/(role+"EA.ex5")).write_bytes(b"fixture")
            stage(root,root,2)
            for role in ("Prop","Personal"):
                slot = root / "drive_c" / ("Phase2"+role)
                self.assertIn(role+"EA",(slot/"TwoSides15.ini").read_text())
                self.assertIn("false",(slot/"MQL5/Presets/TwoSides15.set").read_text())
            self.assertFalse((root/"drive_c/Prop").exists())
