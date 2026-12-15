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

    def test_removal_requires_confirmation_form_and_releases_terminal(self):
        path = r"C:\Accounts\Slot01\terminal64.exe"
        slots = [{"broker": "MetaQuotes-Demo", "login": "1234", "terminal": path}]
        reader = SnapshotReader(slots, [])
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
        accounts.poll()
        owner, waiting = accounts.public()
        self.assertEqual(waiting["diagnostic"], "ACCOUNT_TERMINAL_NOT_CONFIGURED")
        url = f"{PREFIX}/accounts/{owner['id']}/remove"
        data = dict(login=owner["login"], broker=owner["broker"], csrf=csrf)
        self.assertEqual(client.get(url, **self.auth).status_code, 405)
        self.assertEqual(client.post(url, data=data, **self.auth).status_code, 403)
        headers = {"Origin": self.origin}
        self.assertEqual(client.post(url, data={**data, "login": "6789"},
                                     headers=headers, **self.auth).status_code, 404)
        self.assertEqual(client.post(url, data=data, headers=headers, **self.auth).status_code, 303)
        self.assertEqual(client.get(PREFIX + "/eligible.json", **self.auth).json, [])
        restarted = Accounts(self.database, key, snapshot, lambda: self.now, terminals=reader)
        restarted.poll()
        self.assertEqual(observed, [("1234", path), ("6789", path)])
        self.assertEqual([row["login"] for row in restarted.public(eligible_only=True)], ["6789"])
