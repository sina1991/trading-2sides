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
