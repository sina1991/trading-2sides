import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from cryptography.fernet import Fernet
from lab import immediate, feeds, probe, mt5_worker
from lab.app import create
from scripts.portable import provision
from test_direct import Terminal


class Headless(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.rows = [
            dict(openTime=f"1970-01-01T00:0{i}:00Z", open=o, high=h, low=l,
                 close=c, isOpen=False)
            for i, (o, h, l, c) in enumerate(
                [(100, 101, 99, 100), (100, 106, 100, 105), (105, 107, 104, 106)], 7
            )
        ]

    def test_exact_signal(self):
        result = immediate.build(self.rows[::-1], 600)
        self.assertEqual(feeds.signal(result, 601), (600, "BUY"))
        self.rows[1]["close"] = 102
        self.assertFalse(immediate.build(self.rows, 600)["events"])

    def test_reject_stale_future_missing_open_duplicates(self):
        for rows, now in [(self.rows, 660), (self.rows, 599), (self.rows[1:], 600),
                          (self.rows * 2, 600), (self.rows + [dict(self.rows[2], openTime="1970-01-01T00:11:00Z")], 600),
                          (self.rows[:-1]+[dict(self.rows[-1], isOpen=True)], 600)]:
            with self.assertRaises(ValueError):
                immediate.build(rows, now)

    def test_live_candle_ignored(self):
        rows = self.rows + [dict(self.rows[-1], isOpen=True, openTime="1970-01-01T00:10:00Z")]
        self.assertEqual(immediate.build(rows, 620), immediate.build(self.rows, 620))

    def test_portable(self):
        src = self.root / "Program Files/MetaTrader 5"
        src.mkdir(parents=True)
        (src / "config").mkdir()
        binary = b"MZ" + bytes(58) + bytes([64, 0, 0, 0]) + b"PE\0\0\x64\x86"
        binary += bytes([1, 0]) + bytes(16)
        binary += bytes(16) + bytes([4,0,0,0,128,0,0,0]) + bytes(16) + b"test"
        (src / "terminal64.exe").write_bytes(binary[:-1])
        with self.assertRaises(ValueError):
            provision(self.root)
        (src / "terminal64.exe").write_bytes(binary)
        provision(self.root)
        (self.root / "Prop/new").touch()
        provision(self.root)
        self.assertTrue((self.root / "Prop/new").exists())
        self.assertFalse((self.root / "Personal/new").exists())
        self.assertFalse((self.root / "Prop/config").exists())
        (self.root / "Personal/terminal64.exe").write_bytes(b"MZ")
        with self.assertRaises(ValueError):
            provision(self.root)

    def test_probe_only(self):
        runtime = probe.Probe(self.root / "db", Fernet.generate_key())
        self.addCleanup(runtime.db.close)
        term = Terminal(11, 0)
        term.t.tradeapi_disabled = True
        runtime.register(1, "prop", "11", "Broker", "fixture")
        with patch.object(probe, "call", side_effect=lambda i,r,c,op,p: mt5_worker.run(term, "test", c, op, p)) as m:
            self.assertTrue(runtime.test(1, "prop"))
            self.assertEqual(m.call_args.args[3], "probe")
            term.a.login = 22
            self.assertFalse(runtime.test(1, "prop"))
            with self.assertRaises(ValueError):
                probe.observe(1, "prop", {}, "open", {})
            with self.assertRaises(ValueError):
                runtime.start(1, {}, "2026-01-01")
            runtime.step(1)
            self.assertEqual(term.sent, [])

    def test_probe_post(self):
        runtime = probe.Probe(self.root / "db", Fernet.generate_key())
        self.addCleanup(runtime.db.close)
        client = create(runtime, "abcdefghijklmnopqrstuvwxy").test_client()
        args = dict(base_url="http://127.0.0.1:8792", auth=("operator", "abcdefghijklmnopqrstuvwxy"))
        page = client.get("/phase/1", **args)
        self.assertEqual(page.status_code, 200)
        self.assertNotIn("name=execute", page.text)
        csrf = re.search('name=csrf value="([^"]+)"', page.text)[1]
        resp = client.post("/phase/1", **args, data=dict(action="start", csrf=csrf, execute="broker"),
                           headers={"Origin":args["base_url"]})
        self.assertEqual(resp.status_code, 403)

    def test_numeric_failure_only(self):
        runtime = probe.Probe(self.root / "probe", Fernet.generate_key())
        self.addCleanup(runtime.db.close)
        term = Terminal(11, 0)
        term.initialize = lambda *a, **k: False
        term.last_error = lambda: (-10005, "private text")
        runtime.register(1, "prop", "11", "Broker", "fixture")
        with patch.object(probe, "call", side_effect=lambda i,r,c,op,p: mt5_worker.run(term, "test", c, op, p)):
            self.assertFalse(runtime.test(1, "prop"))
            state = runtime.public(1)
            self.assertEqual(state["quotes"]["prop"]["diagnostic"], "MT5_INIT -10005")
            self.assertNotIn("private text", str(state))
            self.assertEqual(term.sent, [])

    def test_snapshot_process_and_display(self):
        import os, sys, json
        from lab import broker
        (self.root / "MetaTrader5.py").write_text("""
from types import SimpleNamespace
def initialize(path, **kw): return True
def shutdown(): pass
def terminal_info(): return SimpleNamespace(connected=True)
def account_info():
    return SimpleNamespace(login=11, server="Broker", currency="USD", balance=1234.56, equity=1230.25)
""")
        terminal = self.root / "terminal64.exe"
        terminal.touch()
        runtime = probe.Probe(self.root / "db", Fernet.generate_key())
        self.addCleanup(runtime.db.close)
        runtime.register(1, "prop", "11", "Broker", "fixture")
        env = dict(MT5_1_PROP=str(terminal), PYTHONPATH=str(self.root),
                   MT5_READER_CMD=json.dumps([sys.executable, "reader.py"]))
        with patch.dict(os.environ, env):
            self.assertTrue(runtime.test(1, "prop"))
            client = create(runtime, "abc").test_client()
            for page in ["/", "/phase/1"]:
                r = client.get(page, base_url="http://127.0.0.1:8792", auth=("operator","abc"))
                self.assertIn("1234.56 USD", r.text)
                self.assertIn("1230.25 USD", r.text)
                self.assertNotIn("fixture", r.text)
            terminal.unlink()
            self.assertFalse(runtime.test(1, "prop"))
            self.assertEqual(runtime.public(1)["quotes"]["prop"]["diagnostic"], "TERMINAL_MISSING")

    def test_pipe_diagnostics(self):
        import sys
        from lab.broker import run_snapshot, ProbeFailure
        with self.assertRaisesRegex(ProbeFailure, "^PYTHON_STDIO$"):
            run_snapshot([sys.executable, "-c", "import sys; sys.exit('Fatal Python error: init_sys_streams: hidden')"], [])
        self.assertEqual(run_snapshot([sys.executable, "-c",
            "import sys;sys.stderr.write('x'*80000);print(sys.stdin.readline())"], ["test"]), ["test"])

    def test_async_duplicate(self):
        import threading, time
        runtime = probe.Probe(self.root / "db", Fernet.generate_key())
        self.addCleanup(runtime.db.close)
        runtime.register(1, "prop", "11", "Broker", "fixture")
        ticket = runtime.public(1)["ticket"]
        entered, release = threading.Event(), threading.Event()

        def hang(*args):
            entered.set()
            release.wait(2)
            return {"failure":"TERMINAL_OFFLINE"}

        with patch.object(probe, "call", side_effect=hang) as m:
            runtime.queue(1, "prop", ticket)
            self.assertTrue(entered.wait(1))
            self.assertEqual(runtime.public(1)["testing"], "prop")
            runtime.queue(1, "prop", ticket)
            release.set()
            for _ in range(100):
                if not runtime.public(1)["testing"]:
                    break
                time.sleep(.01)
            self.assertFalse(runtime.public(1)["testing"])
            runtime.queue(1, "prop", ticket)
            with patch.object(probe, "terminal_count", return_value=1):
                runtime.queue(1, "prop", runtime.public(1)["ticket"])
            self.assertEqual(m.call_count, 1)
            self.assertEqual(runtime.public(1)["quotes"]["prop"]["diagnostic"], "TERMINAL_STILL_RUNNING")

    def test_existing_session(self):
        import time
        runtime = probe.Probe(self.root / "db", Fernet.generate_key())
        self.addCleanup(runtime.db.close)
        runtime.register(1, "prop", "11", "Broker", "fixture")
        def read():
            runtime.queue(1, "prop", runtime.public(1)["ticket"], session=True)
            for _ in range(100):
                if not runtime.public(1)["testing"]:
                    break
                time.sleep(.01)
            return runtime.public(1)["quotes"]["prop"]
        with patch.object(probe, "terminal_count", return_value=0) as count, patch.object(probe, "call") as worker:
            self.assertFalse(read()["connected"])
            count.return_value = 2
            self.assertFalse(read()["connected"])
            worker.assert_not_called()
            count.return_value = 1
            runtime.blocked.add((1, "prop"))
            worker.return_value = dict(login="11", server="Broker", currency="USD",
                                       balance=6000, equity=5990, connected=True)
            self.assertEqual(read()["balance"], 6000)
            self.assertNotIn("password",worker.call_args.args[2])
            self.assertEqual(runtime.load(1)["accounts"]["prop"]["password"],"fixture")
            worker.return_value["login"]="22"
            self.assertFalse(read()["connected"])
        from lab.snapshot import snapshot
        terminal = self.root / "terminal64.exe"
        terminal.touch()
        mock = Terminal(11, 0)
        with patch.object(mock, "initialize", return_value=True) as init:
            result = snapshot(mock,str(terminal),dict(login="11",server="Broker"))
            init.assert_called_once_with(str(terminal), timeout=40000, portable=True)
            self.assertTrue(result["connected"])
