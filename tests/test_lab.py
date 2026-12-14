import os, re, json, tempfile, unittest, secrets, threading
from pathlib import Path
from unittest.mock import patch, Mock
from cryptography.fernet import Fernet
from lab.engine import Lab, Paper, ROLES
from lab.feeds import signal, chart
from lab.reader import inspect
from lab.app import create

DAY = "2026-12-14"
CFG = dict(
    prop=dict(symbol="GOLD", volume=0.8, sl=120, deviation=3),
    personal=dict(symbol="XAUUSD", volume=0.1, sl=60, tp=15, deviation=7),
)


def payload(t=600, side="bull", name="immediate"):
    return dict(
        strategy=name,
        candles=[dict(time=t - j, is_open=j == 0) for j in (180, 120, 60, 0)],
        events=[
            dict(
                first_time=t - 180,
                impulse_time=t - 120,
                third_time=t - 60,
                confirmed_at=t,
                direction=side,
                qualified=True,
                volume=100,
                sl=999,
                tp=999,
            )
        ],
    )


class Fake(Paper):
    def __init__(self):
        self.calls = []
        self.states = []

    def fill(self, x):
        self.calls.append(x)
        ack = super().fill(x)
        if self.states:
            state = self.states.pop(0)
            if state == "timeout":
                raise TimeoutError()
            if state == "crash":
                raise SystemExit()
            if state == "short":
                ack["volume"] /= 2
            else:
                ack["state"] = state
        return ack


class TestLab(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "state"
        self.key = Fernet.generate_key()
        self.password = secrets.token_urlsafe(34)
        self.now = 590
        self.alive = True
        self.fake = Fake()
        self.lab = self.open()

    def open(self):
        lab = Lab(self.path, self.key, self.read, self.fake, lambda: self.now)
        self.addCleanup(lab.db.close)
        return lab

    def read(self, i, r, c):
        if not self.alive:
            raise RuntimeError(self.password)
        return dict(
            login=c["login"],
            server=c["server"],
            connected=True,
            kind="demo" if r == "personal" else "real",
            currency="USD",
            balance=7000 if r == "prop" else 306,
            equity=298,
            password=self.password,
        )

    def prepare(self, i=1):
        for j, r in enumerate(ROLES):
            self.lab.register(i, r, str(12345670 + 10 * i + j), "Test", self.password)
            self.assertTrue(self.lab.test(i, r))

    def arm(self, i=1):
        self.prepare(i)
        self.lab.start(i, CFG, DAY)

    def step(self, i=1, side="bull"):
        self.now = (self.now // 60 + 1) * 60
        self.lab.step(i, lambda: payload(self.now, side))

    def settle(self, i=1, result="L"):
        key = self.lab.public(i)["pair"]["prop"]["intent"]["id"]
        self.lab.settle(i, result, 15 if result == "L" else -60, key)

    def test_registration(self):
        self.prepare()
        self.lab.step(1, lambda: payload())
        self.assertFalse(self.fake.calls)
        view = self.lab.public(1)
        self.assertEqual(view["quotes"]["prop"]["balance"], 7000)
        self.assertEqual(view["quotes"]["personal"]["kind"], "demo")
        for s in (self.password, "12345680"):
            self.assertNotIn(s.encode(), self.path.read_bytes())
            self.assertNotIn(s, json.dumps(view))
        with self.assertRaises(ValueError):
            self.lab.register(1, "personal", "12345680", "Test", self.password)

    def test_separate_test(self):
        with self.assertRaises(ValueError):
            self.lab.start(1, CFG, DAY)
        self.prepare()
        self.alive = False
        with self.assertRaises(ValueError):
            self.lab.start(1, CFG, DAY)
        self.assertEqual(self.lab.public(1)["status"], "setup")

    def test_direction_independence(self):
        for i in [1, 2, 3]:
            self.arm(i)
        self.step()
        self.assertEqual(self.lab.public(2)["status"], "armed")
        self.assertEqual(self.lab.public(3)["count"], 0)
        self.step(2, "bear")
        self.assertEqual(
            [x["side"] for x in self.fake.calls], ["SELL", "BUY", "BUY", "SELL"]
        )
        self.assertEqual([x["tp"] for x in self.fake.calls], [560, 15, 350, 15])
        for x, r in zip(self.fake.calls, ROLES * 2):
            self.assertEqual(x["order"], "market")
            for k, v in CFG[r].items():
                self.assertEqual(x[k], v)

    def test_no_transfer(self):
        self.arm()
        self.step()
        self.settle(result="W")
        self.step()
        self.assertEqual(self.lab.public(1)["status"], "passed")
        self.assertFalse(self.lab.public(2)["accounts"])
        self.assertEqual(len(self.fake.calls), 2)

    def test_limits(self):
        self.arm()
        for n in range(5):
            self.step()
            self.assertEqual(self.fake.calls[-2]["tp"], 560 + 120 * n)
            self.settle()
            if n in (1, 3):
                self.step()
                self.assertEqual(self.lab.public(1)["status"], "day_limit")
                self.lab.next_day(1, "2026-12-" + str(15 + n // 2))
        self.step()
        self.assertEqual(len(self.fake.calls), 10)
        self.assertEqual(self.lab.public(1)["status"], "ended")

    def test_stop(self):
        self.arm()
        self.lab.stop(1)
        self.step()
        self.assertFalse(self.fake.calls)

    def test_disconnect(self):
        self.arm()
        self.step()
        self.alive = False
        self.step()
        self.assertEqual(self.lab.public(1)["status"], "review")

    def test_disconnect_between(self):
        self.arm()

        def fill(x):
            self.alive = False
            return Paper().fill(x)

        self.fake.fill = Mock(side_effect=fill)
        self.step()
        self.assertEqual(self.fake.fill.call_count, 1)
        self.assertEqual(self.lab.public(1)["status"], "review")

    def test_replay(self):
        self.arm()
        self.step()
        self.lab.step(1, lambda: payload())
        self.settle()
        self.lab.step(1, lambda: payload())
        self.lab = self.open()
        self.step()
        self.assertEqual(len(self.fake.calls), 2)
        self.assertEqual(self.lab.public(1)["status"], "review")

    def test_filter(self):
        for name in ["pullback", "immediate_25pip"]:
            with self.assertRaises(ValueError):
                signal(payload(name=name), 600)
        p = payload()
        self.assertIsNone(signal(p, 599))
        self.assertIsNone(signal(p, 660))
        p["events"][0]["qualified"] = False
        self.assertIsNone(signal(p, 600))
        p = payload()
        p["candles"][1]["time"] -= 60
        self.assertIsNone(signal(p, 600))

    def test_ui(self):
        token = secrets.token_hex(20)
        client = create(self.lab, token).test_client()
        origin = "http://127.0.0.1:8792"
        opts = dict(base_url=origin, auth=("operator", token))
        self.assertEqual(client.get("/", base_url=origin).status_code, 401)
        self.assertEqual(client.post("/", **opts).status_code, 403)
        for i in (1, 2, 3):
            pg = client.get("/phase/" + str(i), **opts)
            self.assertEqual(pg.status_code, 200)
        csrf = re.search('name=csrf value="([^"]+)', pg.text)[1]
        data = dict(
            action="register",
            role="personal",
            login="98765432",
            password=self.password,
            server="Test",
            csrf=csrf,
        )
        self.assertEqual(client.post("/phase/3", data=data, **opts).status_code, 403)
        resp = client.post("/phase/3", data=data, headers={"Origin": origin}, **opts)
        self.assertEqual(resp.status_code, 303)
        pg = client.get("/", **opts)
        self.assertNotIn("<form", pg.text)
        self.assertNotIn(self.password, pg.text)
        self.assertIn("••••5432", pg.text)
        self.assertNotIn("98765432", pg.text)
        self.assertFalse(self.fake.calls)

    def test_reader(self):
        m = Mock(spec=["initialize", "account_info", "terminal_info", "shutdown"])
        acc = m.account_info.return_value
        acc.login, acc.server, acc.trade_allowed, acc.trade_mode = (
            123456,
            "Demo",
            False,
            0,
        )
        args = (
            m,
            "terminal",
            dict(login="123456", server="Demo", password=self.password),
        )
        self.assertEqual(inspect(*args)["kind"], "demo")
        acc.trade_mode = 2
        self.assertEqual(inspect(*args)["kind"], "real")
        acc.trade_allowed = True
        with self.assertRaises(ValueError):
            inspect(*args)
        self.assertEqual(m.shutdown.call_count, 3)

    def test_local_hpr(self):
        with patch.dict(os.environ, HPR_TEST_PORT="8767", HPR_TEST_USER="test"), patch(
            "http.client.HTTPConnection"
        ) as conn:
            c = conn.return_value
            r = c.getresponse.return_value
            r.status = 200
            r.read.return_value = json.dumps(payload()).encode()
            self.assertEqual(signal(chart(), 600), (600, "BUY"))
            c.request.assert_called_once_with(
                "GET",
                "/research/chart?limit=30&strategy=immediate",
                headers={"X-HPR-User": "test"},
            )

    def test_concurrent(self):
        self.arm()
        self.now = 600
        ts = [
            threading.Thread(target=self.lab.step, args=(1, lambda: payload()))
            for _ in range(4)
        ]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(len(self.fake.calls), 2)

    def test_ui_lifecycle(self):
        token = secrets.token_hex(20)
        client = create(self.lab, token).test_client()
        origin = "http://127.0.0.1:8792"
        opts = dict(base_url=origin, auth=("operator", token))
        path = "/phase/1"
        csrf = re.search('name=csrf value="([^"]+)', client.get(path, **opts).text)[1]

        def post(action, **data):
            data.update(action=action, csrf=csrf)
            res = client.post(path, data=data, headers={"Origin": origin}, **opts)
            self.assertEqual(res.status_code, 303)
            self.assertNotIn(self.password, res.text)

        for j, r in enumerate(ROLES):
            post(
                "register",
                role=r,
                login=str(123457 + j),
                server="Broker",
                password=self.password,
            )
            post("test", role=r)
        post(
            "start",
            day=DAY,
            **{r + "_" + k: v for r, c in CFG.items() for k, v in c.items()},
        )
        self.assertFalse(self.fake.calls)
        self.step()
        self.assertIn("SELL", client.get(path, **opts).text)
        post("settle", confirmed="yes", id="1:600:prop", outcome="W", net=-70)
        self.assertEqual(self.lab.public(1)["status"], "passed")

    def test_stop_in_flight(self):
        self.arm()

        def fill(intent):
            self.lab.cancel[1].set()
            return Paper().fill(intent)

        self.fake.fill = Mock(side_effect=fill)
        self.step()
        self.assertEqual(self.fake.fill.call_count, 1)
        self.assertEqual(self.lab.public(1)["status"], "review")

    def test_reader_pipe(self):
        from lab.feeds import read_account

        cfg = dict(login="12345", server="Broker", password=self.password)
        with patch.dict(
            os.environ,
            MT5_1_PROP="terminal.exe",
            MT5_READER_CMD='["python","reader.py"]',
        ), patch("lab.feeds.subprocess.run") as proc:
            proc.return_value.stdout = b"{}"
            read_account(1, "prop", cfg)
            self.assertNotIn(self.password, str(proc.call_args.args))
            self.assertIn(self.password.encode(), proc.call_args.kwargs["input"])

    def test_repeated_settlement(self):
        self.arm()
        self.step()
        self.settle()
        self.step()
        with self.assertRaises(ValueError):
            self.lab.settle(1, "W", 1, "1:600:prop")
        self.assertEqual(self.lab.public(1)["status"], "paired")

    def test_stale(self):
        self.prepare()
        self.now += 91
        self.assertFalse(self.lab.public(1)["quotes"]["prop"]["connected"])


def failure(n, result):
    def test(self):
        self.arm()
        self.fake.states = ["filled"] * n + [result]
        if result == "crash":
            with self.assertRaises(SystemExit):
                self.step()
            self.lab = self.open()
        else:
            self.step()
        self.step()
        self.assertEqual(len(self.fake.calls), n + 1)
        self.assertEqual(self.lab.public(1)["status"], "review")

    return test


for n in (0, 1):
    for result in ("partial", "short", "timeout", "disconnected", "rejected", "crash"):
        setattr(TestLab, f"test_{n}_{result}", failure(n, result))
