import re
import tempfile
import unittest
from pathlib import Path

from cryptography.fernet import Fernet

from lab.account_dashboard import Accounts, SnapshotReader, create, PREFIX, VERSION


class AccountDashboardTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / "accounts.sqlite"
        self.now = 100
        self.online = True
        self.accounts = Accounts(self.database, Fernet.generate_key(), self.snapshot, lambda: self.now)
        self.origin = "https://trade.example"
        self.client = create(self.accounts, "operator-token", self.origin).test_client()
        self.auth = {"auth": ("operator", "operator-token")}

    def snapshot(self, account):
        self.assertEqual(account["password"], "fixture-secret")
        return (dict(connected=True, login=account["login"], server=account["server"],
                     balance=6000, equity=5990, currency="USD") if self.online
                else {"failure": "TERMINAL_OFFLINE"})

    def test_registration_polling_and_eligibility(self):
        url = PREFIX + "/"
        self.assertEqual(self.client.get(url).status_code, 401)
        page = self.client.get(url, **self.auth)
        self.assertIn(VERSION, page.text)
        self.assertEqual(page.headers["Referrer-Policy"], "same-origin")
        self.assertEqual(self.client.post(url, headers={"Origin": "null"}, **self.auth).status_code, 403)
        csrf = re.search(r'name="csrf" value="([^"]+)"', page.text)[1]
        data = dict(login="1234", password="fixture-secret", broker="MetaQuotes-Demo", csrf=csrf)
        self.assertEqual(self.client.post(url, data=data, **self.auth).status_code, 403)
        self.assertEqual(self.client.post(url, data=data, headers={"Origin": self.origin}, **self.auth).status_code, 303)
        eligible = PREFIX + "/eligible.json"
        snapshots = PREFIX + "/accounts.json"
        self.assertEqual(self.client.get(eligible, **self.auth).json, [])
        self.accounts.poll()
        row, = self.client.get(eligible, **self.auth).json
        self.assertEqual((row["login"], row["balance"], row["equity"]), ("1234", 6000, 5990))
        self.assertNotIn("fixture-secret", self.client.get(snapshots, **self.auth).text)
        self.assertNotIn(b"fixture-secret", self.database.read_bytes())
        self.now += 31
        self.assertEqual(self.client.get(eligible, **self.auth).json, [])
        self.online = False
        self.accounts.poll()
        self.assertEqual(self.client.get(snapshots, **self.auth).json[0]["diagnostic"], "TERMINAL_OFFLINE")

    def test_manual_assignment_conflict_release_and_reuse(self):
        path = r"C:\Accounts\Slot01\terminal64.exe"
        reader = SnapshotReader([{"terminal": path}], [])
        observed = []

        def snapshot(account):
            if account["terminal"] is None:
                return {"failure": "ACCOUNT_TERMINAL_NOT_CONFIGURED"}
            observed.append((account["login"], account["terminal"]))
            return self.snapshot(account)

        key = Fernet.generate_key()
        accounts = Accounts(self.database, key, snapshot, lambda: self.now, terminals=reader)
        accounts.register("1234", "fixture-secret", "MetaQuotes-Demo")
        accounts.register("6789", "fixture-secret", "MetaQuotes-Demo")
        client = create(accounts, "operator-token", self.origin).test_client()
        page = client.get(PREFIX + "/", **self.auth)
        csrf = re.search(r'name="csrf" value="([^"]+)"', page.text)[1]
        headers = {"Origin": self.origin}
        accounts.poll()
        first, second = accounts.public()
        self.assertEqual(observed, [])

        def submit(account, terminal, action="terminal", origin=headers):
            url = f"{PREFIX}/accounts/{account['id']}/{action}"
            data = dict(login=account["login"], broker=account["broker"], csrf=csrf, terminal=terminal)
            return client.post(url, data=data, headers=origin, **self.auth)

        self.assertEqual(submit(first, path, origin={}).status_code, 403)
        self.assertEqual(submit(first, path + ".tampered").status_code, 409)
        self.assertEqual(submit(first, path).status_code, 303)
        self.assertEqual(submit(second, path).status_code, 409)
        accounts.poll()
        self.assertEqual([row["login"] for row in accounts.public(eligible_only=True)], ["1234"])
        self.assertEqual(submit(first, "").status_code, 303)
        self.assertEqual(len(accounts.public()), 2)
        self.assertEqual(client.get(PREFIX + "/terminals.json", **self.auth).json,
                         [{"path": path, "owner_id": None}])
        self.assertEqual(submit(second, path).status_code, 303)
        restarted = Accounts(self.database, key, snapshot, lambda: self.now, terminals=reader)
        restarted.poll()
        self.assertEqual(observed, [("1234", path), ("6789", path)])
        self.assertEqual(submit(second, "", "remove").status_code, 303)
        self.assertEqual(restarted.public(eligible_only=True), [])
        self.assertEqual(restarted.terminal_options(), [{"path": path, "owner_id": None}])

    def test_discovers_independent_slots(self):
        prefix = self.database.parent / "wine"
        terminal = prefix / "drive_c" / "Accounts" / "Slot01" / "terminal64.exe"
        terminal.parent.mkdir(parents=True)
        terminal.touch()
        linked = terminal.parent.parent / "Linked"
        linked.symlink_to(terminal.parent, target_is_directory=True)
        reader = SnapshotReader([], [], prefix)
        self.assertEqual(list(reader.paths.values()), [r"C:\Accounts\Slot01\terminal64.exe"])

    def test_mt5_init_error_includes_numeric_code(self):
        accounts = Accounts(self.database, Fernet.generate_key(),
                            lambda _: {"failure": "INIT", "code": -10003})
        accounts.register("1234", "fixture-secret", "MetaQuotes-Demo")
        accounts.poll()
        self.assertEqual(accounts.public()[0]["diagnostic"], "INIT (-10003)")


class AccountPhaseTests(unittest.TestCase):
    def setUp(self):
        from datetime import datetime, timezone
        from lab.account_phase import AccountPhase

        self.now = datetime(2026, 12, 15, 13, tzinfo=timezone.utc).timestamp()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        home = Path(directory.name)
        key = Fernet.generate_key()
        self.transport_log = []
        self.open_payloads = []
        self.fail_personal = False

        def snapshot(credential):
            return dict(connected=True, login=credential["login"], server=credential["server"],
                        balance=6000, equity=6000, currency="USD")

        reader = SnapshotReader([
            {"terminal": r"C:\Accounts\A\terminal64.exe"},
            {"terminal": r"C:\Accounts\B\terminal64.exe"},
        ], [])
        self.snapshot = snapshot
        reader.trade = self.trade
        self.accounts = Accounts(home / "accounts.sqlite", key, snapshot, lambda: self.now, terminals=reader)
        for i, broker in enumerate(("Broker-A", "Broker-B"), start=1):
            self.accounts.register(str(i), "fixture-secret", broker)
            path = list(reader.paths.values())[i-1]
            self.accounts.set_terminal(i, str(i), broker, path)
        self.accounts.poll()
        self.db = home / "phase.sqlite"
        self.key = key
        self.engine = AccountPhase(self.db, key, self.accounts, source=self.chart, clock=lambda: self.now)
        self.addCleanup(self.engine.db.close)

    def chart(self):
        return dict(strategy="immediate", candles=[dict(time=t, is_open=False) for t in (self.now - 180, self.now - 120, self.now - 60)],
                    events=[])

    def trade(self, phase, role, credentials, op, payload):
        self.transport_log.append((role, op, credentials["server"]))
        if op == "snapshot":
            return self.snapshot(credentials)
        if op in ("ready", "configuration"):
            return dict(state=op, currency="USD", contract_size=100, base_asset="XAU", quote_asset="USD",
                        stop_cash=float(payload.get("stop_distance") or (10 if payload.get("bracket") else 0)),
                        take_cash=25, symbols=["XAUUSD.a", "XAUUSD.b"],
                        minimum=0.01, maximum=100, step=0.01,
                        terminal_trading=role == "prop", python_api=True, account_trading=True)
        if op == "check":
            return dict(state="ready")
        if op == "open":
            self.open_payloads.append((role, payload))
            if role == "personal" and self.fail_personal:
                raise TimeoutError("response lost")
            return dict(state="filled", position=10, order_id=11, deal=12,
                        stop_price=100, target_price=110,
                        **{key: payload[key] for key in ("id", "side", "volume")})
        if op == "exposure":
            return dict(state="exposure", orders=0, positions=0)
        if op == "status":
            return dict(state="open")
        raise AssertionError(op)

    def settings(self, sl):
        return dict(prop=dict(symbol="XAUUSD.a", volume=0.1, deviation=10, sl=sl),
                    personal=dict(symbol="XAUUSD.b", volume=0.1, deviation=10))

    def test_automatic_entry_retries_temporary_feed_failure(self):
        from lab.immediate import FeedPending

        self.engine.start_selected((1, 2), self.settings(120), 120, 8)
        attempts = []

        def source():
            attempts.append(self.now)
            if len(attempts) == 1:
                raise FeedPending("M1_PENDING")
            return self.chart()

        self.engine.step(source=source)
        state = self.engine.load(1)
        self.assertEqual(state["status"], "armed")
        self.assertEqual(state["feed_wait"]["code"], "M1_PENDING")
        self.engine.step(source=source)
        self.assertEqual(len(attempts), 1)
        self.now += 60
        self.engine.step(source=source)
        state = self.engine.load(1)
        self.assertEqual(state["status"], "armed")
        self.assertNotIn("feed_wait", state)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(self.open_payloads, [])

    def test_inconsistent_feed_snapshot_retries_without_entering(self):
        from datetime import datetime, timezone
        from lab.immediate import build

        def source():
            stamp = datetime.fromtimestamp(self.now - 60, timezone.utc).isoformat()
            bar = dict(openTime=stamp, isOpen=False, open=3700, high=3704, low=3700, close=3704)
            return build([bar, bar], self.now, "spike")

        self.engine.start_selected((1, 2), self.settings(120), 120, 8)
        self.engine.step(source=source)
        state = self.engine.load(1)
        self.assertEqual(state["status"], "armed")
        self.assertEqual(state["feed_wait"]["code"], "M1_INCONSISTENT")
        self.assertEqual(self.open_payloads, [])

    def test_spike_strategy_enters_after_one_fresh_closed_candle(self):
        from unittest.mock import patch
        from datetime import datetime, timezone
        from lab.immediate import build

        def spike_feed(strategy):
            bar_time = datetime.fromtimestamp(self.now - 60, timezone.utc).isoformat()
            rows = [dict(openTime=bar_time, isOpen=False, open=3700, high=3704,
                         low=3700, close=3704)]
            return build(rows, self.now, strategy)

        with patch("lab.account_phase.immediate.chart", side_effect=spike_feed) as source:
            self.engine.start_selected((1, 2), self.settings(120), 120, 8, strategy="spike")
            self.engine.step()
            self.assertEqual(self.open_payloads, [])
            self.now += 60
            self.engine.step()
            source.assert_called_with("spike")
        self.assertEqual(self.engine.public(1)["entry_strategy"], "spike")
        self.assertEqual(self.engine.public(1)["status"], "paired")
        self.assertEqual([(role, payload["side"]) for role, payload in self.open_payloads],
                         [("prop", "BUY"), ("personal", "SELL")])

    def test_later_phases_keep_separate_reports_and_defaults(self):
        for i, target in ((2, 5), (3, 6)):
            self.engine.start_selected((1, 2), self.settings(120), 120, target, i=i)
            self.assertEqual(self.engine.load(i)["target"], 6000 * (100 + target) / 100)
            self.assertEqual(self.engine.load(1)["status"], "setup")
            self.assertEqual(self.engine.reserved(), {1, 2})
            with self.assertRaises(ValueError):
                self.engine.start_selected((1, 2), self.settings(120), 120, 8)
            self.engine.stop(i)
            self.engine.archive(i)
            [(run_id, status)] = self.engine.reports(i)
            self.assertEqual(status, "review")
            self.assertIsNone(self.engine.report(run_id))
            self.assertEqual(self.engine.report(run_id, i=i)["target_percent"], target)
        self.assertEqual(self.engine.reports(), [])

    def test_phase_three_dashboard_starts_selected_strategy(self):
        origin = "https://trade.example"
        auth = {"auth": ("operator", "operator-token")}
        client = create(self.accounts, "operator-token", origin, self.engine).test_client()
        path = PREFIX + "/phase/3"
        page = client.get(path, **auth).text
        self.assertIn('value="0.27"', page)
        csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
        data = dict(csrf=csrf, action="start", confirm="yes", prop_account="1", personal_account="2",
                    prop_symbol="XAUUSD.a", personal_symbol="XAUUSD.b",
                    prop_volume="0.8", personal_volume="0.27", prop_deviation="30",
                    personal_deviation="30", stop_distance="1.5", target_percent="6")
        response = client.post(path, data=data, headers={"Origin": origin}, **auth)
        self.assertEqual(response.status_code, 303)
        self.assertTrue(response.location.endswith("/phase/3"))
        self.assertEqual(self.engine.load(3)["status"], "armed")
        self.assertEqual(self.engine.load(3)["target"], 6360)
        self.assertEqual(self.engine.load(3)["entry_strategy"], "immediate")
        self.assertEqual(self.engine.load(1)["status"], "setup")

    def test_phase_two_resumes_after_daily_limit_and_resizes_after_loss(self):
        self.engine.start_selected((1, 2), self.settings(120), 120, 5, i=2)
        state = self.engine.load(2)
        state.update(status="day_limit", day_pnl=-240, losses=2, count=2)
        self.engine.save(2, state)
        self.engine.step(2)
        self.assertEqual(self.engine.load(2)["status"], "day_limit")
        self.now += 86400
        self.engine.step(2)
        state = self.engine.load(2)
        self.assertEqual((state["status"], state["day_pnl"], state["losses"], state["count"]),
                         ("armed", 0, 0, 2))
        state["quotes"]["prop"].update(balance=5880, equity=5880)
        self.engine.size_entry(2, state)
        self.assertEqual(state["settings"]["prop"]["volume"], 0.09)
        self.assertEqual(state["settings"]["prop"]["sl"], 108)

    def test_closed_prop_dispatches_personal_close_without_extra_status_request(self):
        from unittest.mock import patch

        state = self.engine.load(1)
        state["pair"] = {"prop": {"receipt": {}}, "personal": {"receipt": {}}}
        with patch.object(self.engine, "request", return_value={"state": "closed"}) as request:
            with patch.object(self.engine, "order", side_effect=RuntimeError("exit dispatched")) as order:
                with self.assertRaisesRegex(RuntimeError, "exit dispatched"):
                    self.engine.monitor(1, state)
        request.assert_called_once_with(1, state, "prop", "status", {})
        order.assert_called_once_with(1, state, "personal", "close", {})
        self.assertIn("prop_detected_ms", state["pair"])

    def test_select_accounts_block_excess_risk_and_reserve(self):
        with self.assertRaises(ValueError):
            self.engine.start_selected((1, 2), self.settings(121), 121, 8)
        self.engine.start_selected((1, 2), self.settings(120), 120, 8)
        self.assertEqual(self.engine.reserved(), {1, 2})
        self.assertEqual(self.engine.public(1)["target"], 6480)
        self.assertNotIn("fixture-secret", repr(self.engine.public(1)))
        self.assertFalse(any(op == "open" for _, op, _ in self.transport_log))

    def test_unknown_second_side_is_never_replayed_after_restart(self):
        from lab.account_phase import AccountPhase
        from unittest.mock import patch

        self.engine.start_selected((1, 2), self.settings(120), 120, 8)
        state = self.engine.load(1)
        state["armed_at"] = self.now - 120
        self.engine.save(1, state)
        self.fail_personal = True
        with patch("lab.feeds.signal", return_value=(self.now - 30, "BUY")):
            self.engine.step()
        self.assertEqual(self.engine.public(1)["status"], "review")
        self.assertEqual([role for role, op, _ in self.transport_log if op == "open"], ["prop", "personal"])
        self.assertFalse(any(op == "close" for _, op, _ in self.transport_log))
        restarted = AccountPhase(self.db, self.key, self.accounts, source=self.chart, clock=lambda: self.now)
        self.addCleanup(restarted.db.close)
        restarted.step()
        restarted.inspect()
        self.assertEqual(restarted.reserved(), {1, 2})
        self.assertEqual(restarted.public(1)["recovery"]["prop"]["state"], "open")
        self.assertEqual(sum(op == "open" for _, op, _ in self.transport_log), 2)

    def test_reserved_accounts_cannot_be_changed_and_archive_releases_pair(self):
        origin = "https://trade.example"
        auth = {"auth": ("operator", "operator-token")}
        headers = {"Origin": origin}
        client = create(self.accounts, "operator-token", origin, self.engine).test_client()
        self.assertIn("XAU/USD", client.get(PREFIX + "/phase/1", **auth).text)
        self.engine.start_selected((1, 2), self.settings(120), 120, 8)
        page = client.get(PREFIX + "/phase/1", **auth)
        csrf = re.search(r'name="csrf" value="([^"]+)"', page.text)[1]
        failed = client.post(PREFIX + "/accounts/1/remove", data=dict(login="1", broker="Broker-A", csrf=csrf),
                             headers=headers, **auth)
        self.assertEqual(failed.status_code, 409)
        self.engine.stop(1)
        from unittest.mock import patch
        with patch.object(self.engine, "transport", return_value=dict(state="exposure", positions=1, orders=0)):
            with self.assertRaises(ValueError):
                self.engine.archive()
        self.engine.archive()
        self.assertEqual(self.engine.reserved(), set())
        self.assertEqual(self.engine.public(1)["status"], "setup")
        reports = self.engine.reports()
        self.assertEqual(reports, [(1, "review")])
        self.assertNotIn("fixture-secret", repr(self.engine.report(1)))

    def test_preview_keeps_choices_and_defaults_without_submitting_orders(self):
        origin = "https://trade.example"
        auth = {"auth": ("operator", "operator-token")}
        client = create(self.accounts, "operator-token", origin, self.engine).test_client()
        path = PREFIX + "/phase/1"
        page = client.get(path, **auth).text
        self.assertIn('value="0.8"', page)
        self.assertIn('value="0.1"', page)
        self.assertIn('value="30"', page)
        self.assertNotIn('type="date"', page)
        csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
        data = dict(csrf=csrf, action="preview", prop_account="1", personal_account="2",
                    prop_symbol="XAUUSD.a", personal_symbol="XAUUSD.b",
                    prop_volume="0.70", personal_volume="0.10", prop_deviation="20",
                    personal_deviation="30", stop_distance="1.5", target_percent="8")
        response = client.post(path, data=data, headers={"Origin": origin}, **auth)
        self.assertEqual(response.status_code, 200)
        self.assertIn('value="0.70"', response.text)
        self.assertIn('value="1" selected', response.text)
        self.assertRegex(response.text, r'<option value="XAUUSD.b"\s*>')
        self.assertIn('نتیجهٔ پیش‌نمایش حساب پراپ', response.text)
        self.assertIn('Algo Trading ترمینال غیرفعال است.', response.text)
        self.assertEqual(self.engine.public(1)["status"], "setup")
        self.assertEqual([op for _, op, _ in self.transport_log], ["configuration", "configuration"])

    def test_session_closes_entry_without_preventing_monitoring(self):
        from datetime import datetime, timezone
        from unittest.mock import patch
        self.engine.start_selected((1, 2), self.settings(120), 120, 9)
        self.assertEqual(self.engine.public(1)["target"], 6540)
        self.assertEqual(self.engine.public(1)["day"], "2026-12-15")
        self.now = datetime(2026, 12, 15, 22, tzinfo=timezone.utc).timestamp()
        self.engine.step()
        self.assertEqual(self.engine.public(1)["status"], "ended")
        state = self.engine.load(1)
        self.engine.save(1, dict(state, status="paired"))
        with patch.object(self.engine, "monitor") as monitor:
            self.engine.step()
            monitor.assert_called_once()

    def test_london_and_new_york_change_clocks_on_different_dates(self):
        from datetime import datetime, timezone
        from lab.phase_policy import trading_session
        def instant(month, day, hour):
            return datetime(2026, month, day, hour, tzinfo=timezone.utc).timestamp()
        winter_offset = trading_session(instant(3, 10, 12))
        self.assertEqual(winter_offset["opens"], instant(3, 10, 8))
        self.assertEqual(winter_offset["closes"], instant(3, 10, 21))
        summer_offset = trading_session(instant(6, 15, 12))
        self.assertEqual(summer_offset["opens"], instant(6, 15, 7))
        self.assertEqual(summer_offset["closes"], instant(6, 15, 21))
        self.assertFalse(trading_session(instant(6, 15, 21))["active"])
        self.assertFalse(trading_session(instant(6, 14, 12))["active"])

    def test_direct_entry_uses_selected_brackets_without_strategy(self):
        def no_strategy():
            self.fail("Direct entry must not read the strategy feed")
        self.engine.source = no_strategy
        manual = dict(side="SELL", stop="3005", take="2990")
        self.engine.start_selected((1, 2), self.settings(120), "", 8, manual=manual)
        self.now += 3
        self.engine.step()
        self.assertEqual(self.engine.public(1)["status"], "paired")
        prop, personal = self.open_payloads
        self.assertEqual((prop[0], prop[1]["side"], personal[0], personal[1]["side"]),
                         ("prop", "SELL", "personal", "BUY"))
        self.assertEqual((prop[1]["bracket"]["take"], prop[1]["bracket"]["stop"]), (2990, 3005))
        self.assertNotIn("bracket", personal[1])

    def test_automatic_run_blocks_direct_start_until_resolved(self):
        self.engine.start_selected((1, 2), self.settings(120), 120, 8)
        prior = list(self.transport_log)
        with self.assertRaises(ValueError):
            self.engine.start_selected((1, 2), self.settings(120), "", 8,
                                       manual=dict(side="BUY", stop=2990, take=3005))
        self.assertEqual(prior, self.transport_log)
        self.engine.stop(1)
        with self.assertRaises(ValueError):
            self.engine.start_selected((1, 2), self.settings(120), "", 8,
                                       manual=dict(side="BUY", stop=2990, take=3005))
        self.engine.archive()
        self.assertEqual(self.engine.public(1)["status"], "setup")


class WorkerDiagnosticTests(unittest.TestCase):
    def test_terminal_validation_reports_the_exact_blocking_condition(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from lab.mt5_worker import run

        mt = Mock()
        mt.initialize.return_value = True
        mt.terminal_info.return_value = SimpleNamespace(connected=True, trade_allowed=True, tradeapi_disabled=True)
        mt.account_info.return_value = SimpleNamespace(login=5, server="Broker-A", trade_allowed=True,
                                                        trade_expert=True)
        identity = dict(login="5", server="Broker-A", password="fixture-secret", diagnostics=True)
        payload = dict(symbol="XAUUSD", contract_report=True)
        self.assertEqual(run(mt, "slot", identity, "ready", payload),
                         {"failure": "EXTERNAL_PYTHON_API_DISABLED"})
        mt.terminal_info.return_value.tradeapi_disabled = False
        mt.positions_get.return_value = (object(),)
        mt.orders_get.return_value = ()
        self.assertEqual(run(mt, "slot", identity, "ready", payload), {"failure": "OPEN_POSITIONS"})
        mt.order_send.assert_not_called()

    def test_persistent_worker_reuses_process_and_never_replays_timeout(self):
        import subprocess
        import sys
        from lab.persistent_mt5 import TerminalWorker

        worker = TerminalWorker([sys.executable])
        self.addCleanup(worker.close)
        worker.source = """
def serve():
    import json, os, sys, time
    for line in sys.stdin.buffer:
        payload = json.loads(line)
        if payload == "timeout":
            time.sleep(10)
        print(json.dumps({"pid": os.getpid(), "payload": payload}), flush=True)
"""
        first = worker.call("one")
        second = worker.call("two")
        self.assertEqual(first["pid"], second["pid"])
        self.assertEqual(second["payload"], "two")
        with self.assertRaises(subprocess.TimeoutExpired):
            worker.call("timeout", timeout=0.1)
        self.assertIsNone(worker.process)
        self.assertEqual(worker.call("next")["payload"], "next")

    def test_dashboard_transport_adds_account_role_to_worker_failure(self):
        from unittest.mock import patch
        from lab.broker import ProbeFailure

        path = r"C:\Accounts\Slot01\terminal64.exe"
        reader = SnapshotReader([{"terminal": path}], [])
        credential = dict(terminal=path, login="2", server="Broker-B", password="fixture-secret")
        with patch("lab.persistent_mt5.TerminalWorker.call", return_value={"failure": "INIT", "code": -10005}):
            with self.assertRaisesRegex(ProbeFailure, r"personal: INIT \(-10005\)"):
                reader.trade(1, "personal", credential, "ready", {})


    def test_configuration_waits_for_first_valid_quote(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from lab.mt5_worker import configuration_tick

        mt = Mock()
        quote = SimpleNamespace(bid=2970.0, ask=2970.1)
        mt.symbol_info_tick.side_effect = [None, SimpleNamespace(bid=0, ask=0), quote]
        with patch("lab.mt5_worker.time.sleep") as wait:
            self.assertIs(configuration_tick(mt, "XAUUSD"), quote)
        self.assertEqual(wait.call_count, 2)

    def test_direct_wrong_side_reports_current_quote_and_required_order(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from lab.mt5_worker import bracket_values, ValidationError

        mt = Mock(ORDER_TYPE_BUY=0)
        meta = SimpleNamespace(trade_tick_size=0.01)
        for side, kind, expected in (("BUY", 0, "SL < Ask < TP"), ("SELL", 1, "TP < Bid < SL")):
            bracket = dict(side=side, stop=3001 if kind == 0 else 2999,
                           take=3002 if kind == 0 else 2998)
            with self.assertRaisesRegex(ValidationError, expected):
                bracket_values(mt, dict(bracket=bracket), 3000, kind, meta)
        mt.order_calc_profit.assert_not_called()

    def test_direct_cash_bracket_converts_both_amounts_at_entry_price(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from lab.mt5_worker import resolve_bracket

        mt = Mock(ORDER_TYPE_BUY=0)
        mt.order_calc_profit.side_effect = lambda kind, symbol, size, entry, exit: (exit - entry) * 80
        meta = SimpleNamespace(trade_tick_size=0.01, digits=2)
        bracket = dict(unit="cash", side="BUY", stop=120, take=480)
        prices = resolve_bracket(mt, dict(bracket=bracket, symbol="XAUUSD", volume=0.8), 3681.68, 0, meta)
        self.assertEqual(prices[:2], (3680.18, 3687.68))
        self.assertAlmostEqual(prices[2], 120)
        self.assertAlmostEqual(prices[3], 480)

    def test_check_reports_rejected_stage_without_sending_order(self):
        from unittest.mock import Mock, patch
        from lab.mt5_worker import execute

        mt = Mock()

        def reject(_mt, _payload, _position, *, report, demo):
            report.update(stage="ORDER_CHECK", retcode=10019, free=131.0, required=155.0)
            raise ValueError()

        with patch("lab.mt5_worker.account"), patch("lab.mt5_worker.prepare", side_effect=reject):
            report = execute(mt, {"diagnostics": True}, "check", {"role": "prop"})
        self.assertEqual(report, dict(state="blocked", stage="ORDER_CHECK", retcode=10019,
                                      free=131.0, required=155.0))
        mt.order_send.assert_not_called()

    def test_explicit_tick_offset_requires_an_advancing_tick(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from lab.mt5_worker import quote, ValidationError

        mt = Mock()
        first = SimpleNamespace(ask=3674.42, bid=3674.27, time=8204, time_msc=8204000)
        second = SimpleNamespace(ask=3674.43, bid=3674.28, time=8204, time_msc=8204200)
        mt.symbol_info_tick.side_effect = [first, second]
        report = {}
        with patch("lab.mt5_worker.time.time", return_value=1000), patch("lab.mt5_worker.time.sleep"):
            self.assertIs(quote(mt, "XAUUSD", report, False, 120), second)
        self.assertEqual((report["tick_age_seconds"], report["adjusted_age_seconds"]), (-7204, -4))

        mt.symbol_info_tick.side_effect = None
        mt.symbol_info_tick.return_value = first
        with patch("lab.mt5_worker.time.time", return_value=1000), patch("lab.mt5_worker.time.sleep"), \
             patch("lab.mt5_worker.time.monotonic", side_effect=[0, 0, 5]):
            with self.assertRaisesRegex(ValidationError, "WAIT_NEW_TICK"):
                quote(mt, "XAUUSD", {}, False, 120)

        with patch("lab.mt5_worker.time.time", return_value=1000), \
             patch("lab.mt5_worker.time.monotonic", side_effect=[0, 5]):
            with self.assertRaisesRegex(ValidationError, "TICK_TIME"):
                quote(mt, "XAUUSD", {}, False, 0)

    def test_acknowledged_order_recovers_exact_closed_trade_without_sending(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from lab.mt5_worker import execute, MAGIC

        mt = Mock(ORDER_TYPE_BUY=0, DEAL_ENTRY_IN=0, DEAL_ENTRY_OUT=1, DEAL_REASON_TP=5,
                  DEAL_REASON_SL=4)
        entry = SimpleNamespace(ticket=123, order=456, magic=MAGIC, entry=0,
                                symbol="XAUUSD", volume=0.8, type=0, position_id=789,
                                price=3682.94, time_msc=1000, profit=0, commission=-3, swap=0, fee=0)
        exit_deal = SimpleNamespace(ticket=124, order=457, magic=MAGIC, entry=1,
                                    symbol="XAUUSD", volume=0.8, type=1, position_id=789, reason=5,
                                    price=3688.94, time_msc=2000, profit=480, commission=-3, swap=0, fee=0)
        mt.positions_get.return_value = mt.orders_get.return_value = ()
        mt.history_deals_get.side_effect = [(entry,), (entry, exit_deal)]
        intent = dict(order_id=456, deal=123, symbol="XAUUSD", volume=0.8, side="BUY", role="prop")
        with patch("lab.mt5_worker.account"):
            result = execute(mt, {"diagnostics": True}, "recover_acknowledged", intent)
        self.assertEqual((result["state"], result["position"], result["net"]), ("closed", 789, 474))
        self.assertEqual((result["order_id"], result["deal"]), (456, 123))
        mt.order_send.assert_not_called()

    def test_worker_larger_than_windows_command_limit_loads_over_stdin(self):
        import sys
        from lab.broker import run_snapshot

        source = ("#" + "x" * 40000 + "\n"
                  "import json, sys\n"
                  "assert len(sys.argv[0]) < 100 and __name__ == '__main__'\n"
                  "request = json.loads(sys.stdin.buffer.readline())\n"
                  "print(json.dumps({'operation': request[2]}), flush=True)\n")
        result = run_snapshot([sys.executable], ["terminal", {"password": "fixture-secret"},
                                                "recover_acknowledged", {}], source=source)
        self.assertEqual(result, {"operation": "recover_acknowledged"})

    def test_receipt_recovery_uses_order_position_when_deal_ticket_query_fails(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from lab.mt5_worker import execute, MAGIC

        mt = Mock(ORDER_TYPE_BUY=0, DEAL_ENTRY_IN=0, DEAL_ENTRY_OUT=1, DEAL_REASON_TP=5,
                  DEAL_REASON_SL=4)
        order_id, deal_id, position_id = 59831205849, 59413383935, 59831205849
        entry = SimpleNamespace(ticket=deal_id, order=order_id, magic=MAGIC, entry=0,
                                symbol="XAUUSD", volume=0.8, type=0, position_id=position_id,
                                price=3682.94, time_msc=1000, profit=0, commission=-3, swap=0, fee=0)
        exit_deal = SimpleNamespace(ticket=124, order=457, magic=MAGIC, entry=1,
                                    symbol="XAUUSD", volume=0.8, type=1, position_id=position_id,
                                    reason=4, price=3681.44, time_msc=2000, profit=-120, commission=-3,
                                    swap=0, fee=0)
        mt.positions_get.return_value = mt.orders_get.return_value = ()
        mt.history_deals_get.side_effect = [None, (entry, exit_deal), None]
        mt.last_error.return_value = (-2, "invalid arguments")
        mt.history_orders_get.return_value = (SimpleNamespace(ticket=order_id, position_id=position_id),)
        intent = dict(order_id=order_id, deal=deal_id, symbol="XAUUSD", volume=0.8, side="BUY", role="prop")
        with patch("lab.mt5_worker.account"):
            result = execute(mt, {"diagnostics": True}, "recover_acknowledged", intent)
        self.assertEqual((result["state"], result["reason"], result["net"]), ("closed", "sl", -126))
        mt.history_orders_get.assert_called_once_with(ticket=order_id)
        mt.order_send.assert_not_called()

    def test_fill_confirmation_can_use_exact_live_position_without_history(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from lab.mt5_worker import confirm_execution, MAGIC

        order_id, deal_id = 59831205849, 59413383935
        intent = dict(id="1:1797343966:prop", symbol="XAUUSD", role="prop", side="BUY", volume=0.8)
        request = dict(type=0, sl=3681.81, tp=3689.31)
        record = dict(order_id=order_id, deal=deal_id, price=3682.94)
        position = SimpleNamespace(identifier=order_id, ticket=order_id, magic=MAGIC,
                                   comment=intent["id"], symbol="XAUUSD", type=0, volume=0.8,
                                   price_open=3682.94, sl=3681.81, tp=3689.31)
        mt = Mock(POSITION_TYPE_BUY=0)
        mt.positions_get.return_value = (position,)
        mt.orders_get.return_value = ()
        mt.history_deals_get.return_value = None
        mt.history_orders_get.return_value = None

        def confirm():
            with patch("lab.mt5_worker.account"), patch("lab.mt5_worker.time.sleep"):
                return confirm_execution(mt, {"diagnostics": True}, intent, request, dict(record), False)

        result = confirm()
        self.assertEqual((result["state"], result["evidence"], result["position"]),
                         ("filled", "exact_position", order_id))

        position.ticket = order_id + 1
        self.assertEqual(confirm()["state"], "unconfirmed")
        position.ticket = order_id
        position.sl = 0
        self.assertEqual(confirm()["state"], "unconfirmed")
        mt.order_send.assert_not_called()
