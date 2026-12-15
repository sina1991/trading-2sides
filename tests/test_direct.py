"""Contract tests with fake terminals only. Never import the MT5 binary."""

import re
import secrets
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace as NS
from cryptography.fernet import Fernet
from lab.app import create
from lab.broker import Direct
from lab import mt5_worker as worker
from test_lab import CFG, DAY, payload


class Terminal:
    ORDER_TYPE_BUY = POSITION_TYPE_BUY = 0
    ORDER_TYPE_SELL = POSITION_TYPE_SELL = 1
    ORDER_FILLING_FOK = 0
    ORDER_FILLING_IOC = 1
    SYMBOL_TRADE_EXECUTION_MARKET = 2
    TRADE_ACTION_DEAL = 1
    DEAL_ENTRY_IN = 0
    DEAL_ENTRY_OUT = 1
    DEAL_REASON_TP = 5
    DEAL_REASON_SL = 4
    TRADE_RETCODE_DONE = 10009
    TRADE_RETCODE_DONE_PARTIAL = 10010

    def __init__(self, n, mode):
        self.a = NS(
            login=n,
            trade_mode=mode,
            server="Broker",
            currency="USD",
            balance=6000 if n == 11 else 200,
            equity=180,
            trade_allowed=True,
            trade_expert=True,
        )
        self.t = NS(connected=True, trade_allowed=True, tradeapi_disabled=False)
        self.pos = None
        self.history = []
        self.sent = []
        self.problem = ""
        self.after = None

    def initialize(self, *args, **kw):
        return True

    def shutdown(self):
        pass

    def terminal_info(self):
        return self.t

    def account_info(self):
        return self.a

    def orders_get(self):
        return ()

    def positions_get(self):
        return (self.pos,) if self.pos else ()

    def history_deals_get(self, position):
        return tuple(d for d in self.history if d.position_id == position)

    def symbol_select(self, *args):
        return True

    def symbol_info(self, s):
        return NS(
            volume_min=0.01,
            volume_max=10,
            volume_step=0.01,
            trade_tick_size=0.01,
            digits=2,
            filling_mode=3,
            trade_exemode=2,
        )

    def symbol_info_tick(self, s):
        return NS(
            ask=2000.1,
            bid=2000,
            time=time.time() - (100 if self.problem == "stale" else 0),
        )

    def order_calc_profit(self, kind, symbol, volume, entry, exit):
        return round((exit - entry) * 100 * volume * (-1 if kind else 1), 2)

    def order_check(self, req):
        return NS(retcode=int(self.problem == "check"))

    def exit(self, reason, net):
        p = self.pos
        self.history.append(
            NS(
                position_id=p.identifier,
                entry=1,
                time_msc=time.time_ns() // 1000000,
                symbol=p.symbol,
                volume=p.volume,
                profit=net,
                reason=reason,
                commission=0,
                swap=0,
                fee=0,
            )
        )
        self.a.balance += net
        self.pos = None

    def order_send(self, req):
        self.sent.append(req)
        n = len(self.sent)
        result = NS(
            order=n, deal=n + 100, volume=req["volume"], retcode=self.TRADE_RETCODE_DONE
        )
        if self.problem == "partial":
            result.volume /= 2
            result.retcode = self.TRADE_RETCODE_DONE_PARTIAL
            return result
        if self.problem == "reject":
            result.retcode = 10006
            result.volume = 0
            return result
        if self.problem == "timeout":
            raise TimeoutError()
        if "position" in req:
            assert req["position"] == self.pos.ticket and req["type"] != self.pos.type
            self.exit(99, 15)
        else:
            assert self.pos is None
            self.pos = NS(
                ticket=n + 50,
                identifier=n + 5,
                magic=req["magic"],
                symbol=req["symbol"],
                volume=req["volume"],
                type=req["type"],
                sl=req.get("sl", 0),
                tp=req.get("tp", 0),
            )
            self.history.append(
                NS(
                    position_id=n + 5,
                    entry=0,
                    order=n,
                    magic=req["magic"],
                    ticket=n + 100,
                    symbol=req["symbol"],
                    volume=req["volume"],
                    profit=0,
                    commission=0,
                    swap=0,
                    fee=0,
                )
            )
        if self.after:
            self.after()
        return result


class DirectTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.sqlite"
        self.key = Fernet.generate_key()
        # One simulated clock for M1, fake ticks and the worker deadline.
        # A wall-clock minute rollover must not expire a simulated request.
        self.now = 595
        clock = patch("time.time", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.p = Terminal(11, 0)
        self.r = Terminal(22, 2)
        self.secret = secrets.token_urlsafe(34)
        self.connect()
        for role, n in [("prop", 11), ("personal", 22)]:
            self.lab.register(1, role, str(n), "Broker", self.secret)
            self.assertTrue(self.lab.test(1, role))

    def connect(self):
        def transport(i, r, c, op, p):
            return worker.run(self.p if r == "prop" else self.r, "test", c, op, p)

        self.lab = Direct(
            self.path, self.key, transport, lambda: self.now, source=lambda: payload()
        )
        self.addCleanup(self.lab.db.close)

    def start(self):
        self.lab.start(1, CFG, DAY)
        self.assertEqual(self.p.sent + self.r.sent, [])
        self.now += 5

    def step(self, side="bull"):
        self.lab.step(1, lambda: payload(self.now, side))
        return self.lab.public(1)["status"]

    def test_pair_and_close(self):
        self.start()
        self.assertEqual(self.step(), "paired")
        self.assertEqual(self.step(), "paired")
        self.assertEqual(len(self.r.sent), 1)
        p = self.p.sent[0]
        r = self.r.sent[0]
        self.assertEqual((p["type"], r["type"]), (1, 0))
        self.assertEqual((p["volume"], r["volume"]), (0.8, 0.1))
        self.assertEqual((p["sl"], p["tp"]), (2001.5, 1994))
        self.assertEqual(r["sl"], 1993.6)
        self.assertNotIn("tp", r)
        self.p.exit(4, -120)
        self.assertEqual(self.step(), "armed")
        self.assertEqual(self.r.sent[-1]["position"], 51)
        self.step()
        self.assertEqual(len(self.p.sent), 1)
        self.now += 60
        self.assertEqual(self.step("bear"), "paired")
        self.assertEqual(self.p.sent[-1]["type"], 0)
        self.assertEqual(self.r.sent[-1]["type"], 1)
        self.assertEqual(self.p.sent[-1]["tp"], 2007.6)
        self.p.exit(5, 600)
        self.assertEqual(self.step(), "passed")
        self.assertFalse(self.lab.public(2)["accounts"])

    def test_expired_at_worker_boundary(self):
        self.start()
        send = self.lab.transport

        def delayed(i, role, credentials, op, params):
            if role == "prop" and op == "open":
                self.now = params["deadline"]
            return send(i, role, credentials, op, params)

        self.lab.transport = delayed
        self.assertEqual(self.step("bear"), "review")
        self.assertFalse(self.p.sent or self.r.sent)

    def test_follow_with_broker_guard(self):
        clean = dict(CFG, personal=dict(symbol="XAUUSD", volume=0.1, deviation=7))
        self.lab.start(1, clean, DAY)
        self.now += 5
        self.assertEqual(self.step("bear"), "paired")
        self.assertEqual(self.p.sent[0]["type"], 0)
        self.assertEqual(self.r.sent[0]["type"], 1)
        for obj in [
            self.r.sent[0],
            self.lab.public(1)["settings"]["personal"],
            self.lab.public(1)["pair"]["personal"]["receipt"],
        ]:
            self.assertNotIn("tp", obj)
        self.assertEqual((self.r.pos.sl, self.r.pos.tp), (2006.5, 0))

    def test_manual_prop_close(self):
        self.start()
        self.step()
        self.p.exit(99, -40)
        self.assertEqual(self.step(), "review")
        self.assertIsNone(self.r.pos)
        self.assertEqual(self.r.sent[-1]["position"], 51)
        self.step()
        self.assertEqual(len(self.r.sent), 2)

    def test_guard_recomputed_after_prop_loss(self):
        self.start()
        self.step()
        receipt = self.lab.load(1)["pair"]["personal"]["receipt"]
        self.assertEqual((receipt["expected_loss"], receipt["guard_loss"]), (60, 65))
        self.p.exit(4, -120)
        self.step()
        self.now += 60
        self.step("bear")
        receipt = self.lab.load(1)["pair"]["personal"]["receipt"]
        self.assertEqual((receipt["expected_loss"], receipt["guard_loss"]), (75, 80))
        self.assertEqual(self.r.sent[-1]["sl"], 2008)

    def test_guard_exit_waits_for_prop_without_duplicate_orders(self):
        self.start()
        self.step()
        self.r.exit(4, -65)
        self.assertEqual(self.step(), "paired")
        self.assertTrue(self.lab.load(1)["exit_only"])
        self.assertTrue(self.lab.load(1)["pair"]["guard_triggered"])
        self.assertEqual(self.step(), "paired")
        self.assertEqual((len(self.p.sent), len(self.r.sent)), (1, 1))
        self.p.exit(5, 480)
        self.assertEqual(self.step(), "review")
        self.assertEqual(len(self.r.sent), 1)
        closed = self.lab.load(1)["closed"][-1]
        self.assertEqual(closed["personal"]["net"], -65)

    def test_delayed_prop_status_after_both_broker_exits(self):
        self.start()
        self.step()
        self.p.exit(5, 480)
        self.r.exit(4, -65)
        self.assertEqual(self.step(), "passed")
        self.step()
        self.assertEqual(len(self.r.sent), 1)

    def test_early_guard_and_later_prop_close_between_polls(self):
        self.start()
        self.step()
        self.r.exit(4, -65)
        self.r.history[-1].time_msc = 1000
        self.p.exit(5, 480)
        self.p.history[-1].time_msc = 2000
        self.assertEqual(self.step(), "review")
        self.assertTrue(self.lab.load(1)["closed"][-1]["guard_triggered"])
        self.assertEqual(len(self.r.sent), 1)

    def test_guard_works_with_prop_connection_lost(self):
        self.start()
        self.step()
        self.p.t.connected = False
        self.r.exit(4, -65)
        self.assertEqual(self.step(), "paired")
        self.assertEqual(len(self.r.sent), 1)
        self.p.t.connected = True
        self.p.exit(5, 480)
        self.assertEqual(self.step(), "review")
        self.assertEqual(len(self.r.sent), 1)

    def test_missing_or_changed_broker_guard_halts(self):
        self.start()
        self.step()
        self.r.pos.sl = 0
        self.assertEqual(self.step(), "review")
        self.assertEqual(len(self.r.sent), 1)

    def test_invalid_guard_never_sends(self):
        self.start()
        self.step()
        intent = self.lab.load(1)["pair"]["personal"]["intent"]
        self.r.pos = None
        for value in (0, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                worker.prepare(self.r, dict(intent, guard_loss=value))
        self.assertEqual(len(self.r.sent), 1)

    def test_guard_not_confirmed_does_not_pair(self):
        self.start()
        self.r.after = lambda: setattr(self.r.pos, "sl", 0)
        self.assertEqual(self.step(), "review")
        self.assertEqual((len(self.p.sent), len(self.r.sent)), (1, 1))

    def test_definitive_follower_rejection_rolls_back_prop_once(self):
        self.start()
        self.r.problem = "reject"
        self.assertEqual(self.step(), "review")
        self.assertIsNone(self.p.pos)
        self.step()
        self.assertEqual((len(self.p.sent), len(self.r.sent)), (2, 1))

    def test_guard_closes_between_observation_and_close_request(self):
        self.start()
        self.step()
        send = self.lab.transport
        def racing(i, role, credentials, op, params):
            if role == "personal" and op == "close":
                self.r.exit(4, -65)
            return send(i, role, credentials, op, params)
        self.lab.transport = racing
        self.p.exit(5, 480)
        self.assertEqual(self.step(), "passed")
        self.assertEqual(len(self.r.sent), 1)

    def test_follower_filled_then_timeout_never_rolls_back_blindly(self):
        self.start()
        def lost_reply():
            raise TimeoutError()
        self.r.after = lost_reply
        self.assertEqual(self.step(), "review")
        self.assertIsNotNone(self.r.pos)
        self.assertIsNotNone(self.p.pos)
        self.step()
        self.assertEqual((len(self.p.sent), len(self.r.sent)), (1, 1))

    def test_rollback_timeout_never_resubmits(self):
        self.start()
        self.r.problem = "reject"
        send = self.lab.transport
        def lost_close(i, role, credentials, op, params):
            if role == "prop" and op == "close":
                self.p.problem = "timeout"
            return send(i, role, credentials, op, params)
        self.lab.transport = lost_close
        self.assertEqual(self.step(), "review")
        self.assertTrue(self.lab.load(1)["rollback_reserved"])
        self.p.problem = ""
        self.step()
        self.assertEqual((len(self.p.sent), len(self.r.sent)), (2, 1))

    def test_prop_exit_during_follower_fill(self):
        self.start()
        def during_fill():
            self.r.after = None
            self.p.exit(4, -120)

        self.r.after = during_fill
        self.assertEqual(self.step(), "armed")
        self.assertIsNone(self.r.pos)
        self.assertEqual(len(self.r.sent), 2)

    def test_recover_observation_only(self):
        self.start()
        self.step()
        self.r.t.connected = False
        self.p.exit(4, -120)
        self.assertEqual(self.step(), "paired")
        self.assertTrue(self.lab.public(1)["exit_only"])
        self.assertEqual(len(self.r.sent), 1)
        self.r.t.connected = True
        self.assertEqual(self.step(), "review")
        self.assertIsNone(self.r.pos)
        self.step()
        self.assertEqual(len(self.r.sent), 2)
        self.assertEqual(len(self.p.sent), 1)

    def test_unknown_close_never_resubmitted(self):
        self.start()
        self.step()
        self.p.exit(4, -120)
        self.r.problem = "timeout"
        self.assertEqual(self.step(), "review")
        self.r.problem = ""
        self.step()
        self.assertEqual(len(self.r.sent), 2)

    def test_missing_personal_fields_ui(self):
        token = secrets.token_hex(20)
        client = create(self.lab, token).test_client()
        for i in [1, 2, 3]:
            page = client.get(
                "/phase/" + str(i),
                base_url="http://127.0.0.1:8792",
                auth=("operator", token),
            )
            self.assertIn('name="prop_sl"', page.text)
            self.assertIn('name="personal_volume"', page.text)
            self.assertNotIn('name="personal_sl"', page.text)
            self.assertNotIn('name="personal_tp"', page.text)

    def test_restart(self):
        self.start()
        self.step()
        self.connect()
        self.assertEqual(self.step(), "review")
        self.assertEqual(len(self.p.sent), 1)

    def test_stop_between(self):
        self.start()
        self.p.after = lambda: self.lab.cancel[1].set()
        self.assertEqual(self.step(), "review")
        self.assertFalse(self.r.sent)

    def test_no_personal_after_prop_exit(self):
        self.start()
        self.p.after = lambda: self.p.exit(4, -120)
        self.assertEqual(self.step(), "review")
        self.assertFalse(self.r.sent)

    def test_wrong_account(self):
        self.start()
        self.r.a.login = 10
        self.assertEqual(self.step(), "review")
        self.assertFalse(self.p.sent)

    def test_permission(self):
        self.p.a.trade_allowed = False
        self.assertFalse(self.lab.test(1, "prop"))
        self.assertFalse(self.p.sent)

    def test_unrelated_position(self):
        self.start()
        self.step()
        self.p.exit(4, -120)
        self.r.pos.identifier = 999
        self.assertEqual(self.step(), "review")
        self.assertEqual(len(self.r.sent), 1)

    def test_personal_first(self):
        self.start()
        self.step()
        self.r.exit(5, 15)
        self.assertEqual(self.step(), "review")
        self.assertEqual(len(self.p.sent), 1)

    def test_close_rejection(self):
        self.start()
        self.step()
        self.p.exit(4, -120)
        self.r.problem = "reject"
        self.assertEqual(self.step(), "review")
        self.step()
        self.assertEqual(len(self.r.sent), 2)

    def test_net_short(self):
        self.start()
        self.step()
        self.p.exit(5, 479)
        self.assertEqual(self.step(), "review")

    def test_limits(self):
        self.start()
        for j in range(5):
            self.assertEqual(self.step(), "paired")
            self.p.exit(4, -120)
            state = self.step()
            self.now += 60
            if j in (1, 3):
                self.assertEqual(state, "day_limit")
                self.step()
                self.lab.next_day(1, "2026-12-" + str(15 + j // 2))
                self.now += 60
        self.assertEqual(self.step(), "ended")
        self.assertEqual(len(self.p.sent), 5)

    def test_hpr_missing(self):
        self.lab.source = lambda: {}
        with self.assertRaises(ValueError):
            self.lab.start(1, CFG, DAY)
        self.assertEqual(self.lab.public(1)["status"], "setup")
        self.assertFalse(self.p.sent + self.r.sent)

    def test_risk_ceiling(self):
        self.lab.start(1, dict(CFG, prop=dict(CFG["prop"], sl=350)), DAY)
        self.now += 5
        self.assertEqual(self.step(), "review")
        self.assertFalse(self.p.sent + self.r.sent)

    def test_changed_type_does_not_change_permissions(self):
        self.p.a.trade_mode = 2
        self.r.a.trade_mode = 0
        self.start()
        self.assertEqual(self.step(), "paired")
        self.assertNotIn("kind", self.lab.public(1)["quotes"]["prop"])

    def test_direct_post(self):
        token = secrets.token_hex(20)
        client = create(self.lab, token).test_client()
        origin = "http://127.0.0.1:8792"
        opt = dict(auth=("operator", token), base_url=origin)
        page = client.get("/phase/1", **opt)
        csrf = re.search('name=csrf value="([^"]+)', page.text)[1]
        data = dict(csrf=csrf, action="start", execute="broker", day=DAY)
        data.update({r + "_" + k: v for r, c in CFG.items() for k, v in c.items()})
        res = client.post("/phase/1", data=data, headers={"Origin": origin}, **opt)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(self.lab.public(1)["status"], "armed")
        self.assertFalse(self.p.sent + self.r.sent)
        self.assertNotIn(self.secret.encode(), self.path.read_bytes())

    def test_form(self):
        token = secrets.token_hex(20)
        client = create(self.lab, token).test_client()
        origin = "http://127.0.0.1:8792"
        opt = dict(auth=("operator", token), base_url=origin)
        page = client.get("/phase/1", **opt)
        self.assertIn("اجرای مستقیم", page.text)
        self.assertNotIn("Investor", page.text)
        self.assertNotIn(self.secret, page.text)
        csrf = re.search('name=csrf value="([^"]+)', page.text)[1]
        for action in ["start", "settle"]:
            r = client.post(
                "/phase/1",
                data=dict(csrf=csrf, action=action, confirmed="yes"),
                headers={"Origin": origin},
                **opt
            )
            self.assertEqual(r.status_code, 400)
        self.start()
        self.step()
        page = client.get("/phase/1", **opt)
        self.assertIn("Position 6", page.text)
        self.assertNotIn("name=outcome", page.text)


def failure(role, problem):
    def test(self):
        self.start()
        getattr(self, role).problem = problem
        self.assertEqual(self.step(), "review")
        self.step()
        if problem in ("check", "stale"):
            self.assertEqual(self.p.sent + self.r.sent, [])
        else:
            self.assertEqual(len(self.p.sent), 2 if role == "r" and problem == "reject" else 1)
            self.assertEqual(len(self.r.sent), int(role == "r"))

    return test


for role in ("p", "r"):
    for problem in ("partial", "timeout", "reject", "check", "stale"):
        setattr(DirectTests, "test_" + role + "_" + problem, failure(role, problem))
