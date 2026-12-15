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
        from lab.account_phase import AccountPhase

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        home = Path(directory.name)
        key = Fernet.generate_key()
        self.transport_log = []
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
        self.accounts = Accounts(home / "accounts.sqlite", key, snapshot, lambda: 1000, terminals=reader)
        for i, broker in enumerate(("Broker-A", "Broker-B"), start=1):
            self.accounts.register(str(i), "fixture-secret", broker)
            path = list(reader.paths.values())[i-1]
            self.accounts.set_terminal(i, str(i), broker, path)
        self.accounts.poll()
        self.db = home / "phase.sqlite"
        self.key = key
        self.engine = AccountPhase(self.db, key, self.accounts, source=self.chart, clock=lambda: 1000)
        self.addCleanup(self.engine.db.close)

    def chart(self):
        return dict(strategy="immediate", candles=[dict(time=t, is_open=False) for t in (840, 900, 960)],
                    events=[])

    def trade(self, phase, role, credentials, op, payload):
        self.transport_log.append((role, op, credentials["server"]))
        if op == "snapshot":
            return self.snapshot(credentials)
        if op == "ready":
            return dict(state="ready", currency="USD", contract_size=100, base_asset="XAU", quote_asset="USD")
        if op == "check":
            return dict(state="ready")
        if op == "open":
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

    def test_select_accounts_block_excess_risk_and_reserve(self):
        with self.assertRaises(ValueError):
            self.engine.start_selected((1, 2), self.settings(121), "2026-12-15")
        self.engine.start_selected((1, 2), self.settings(120), "2026-12-15")
        self.assertEqual(self.engine.reserved(), {1, 2})
        self.assertEqual(self.engine.public(1)["target"], 6480)
        self.assertNotIn("fixture-secret", repr(self.engine.public(1)))
        self.assertFalse(any(op == "open" for _, op, _ in self.transport_log))

    def test_unknown_second_side_is_never_replayed_after_restart(self):
        from lab.account_phase import AccountPhase
        from unittest.mock import patch

        self.engine.start_selected((1, 2), self.settings(120), "2026-12-15")
        state = self.engine.load(1)
        state["armed_at"] = 900
        self.engine.save(1, state)
        self.fail_personal = True
        with patch("lab.feeds.signal", return_value=(960, "BUY")):
            self.engine.step()
        self.assertEqual(self.engine.public(1)["status"], "review")
        self.assertEqual([role for role, op, _ in self.transport_log if op == "open"], ["prop", "personal"])
        self.assertFalse(any(op == "close" for _, op, _ in self.transport_log))
        restarted = AccountPhase(self.db, self.key, self.accounts, source=self.chart, clock=lambda: 1000)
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
        self.engine.start_selected((1, 2), self.settings(120), "2026-12-15")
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
