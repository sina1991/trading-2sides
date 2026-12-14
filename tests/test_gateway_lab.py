import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from lab.app import create, read_secret, PREFIX, ORIGIN
from lab.engine import initial
from scripts import register_login as gateway


class Gateway(unittest.TestCase):
    def setUp(self):
        self.lab = Mock()
        self.lab.public.side_effect = lambda i: initial()
        self.user = "operator@example.org"
        self.client = create(self.lab, None, self.user).test_client()
        self.base = "http://127.0.0.1:8792"
        self.headers = {"X-Lab-Email": self.user}

    def test_isolation(self):
        for headers in ({}, {"X-Lab-Email": "other@example.org"}):
            self.assertEqual(
                self.client.get(
                    PREFIX + "/", headers=headers, base_url=self.base
                ).status_code,
                403,
            )
        local = create(self.lab, "abc").test_client()
        self.assertEqual(
            local.get("/", headers=self.headers, base_url=self.base).status_code, 401
        )
        self.lab.public.assert_not_called()

    def test_prefix(self):
        for suffix in ("", "phase/1", "phase/2", "phase/3"):
            r = self.client.get(
                PREFIX + "/" + suffix, headers=self.headers, base_url=self.base
            )
            self.assertEqual(r.status_code, 200)
            self.assertIn('href="' + PREFIX + '/phase/2"', r.text)
            self.assertNotIn('href="/phase/', r.text)

    def test_post(self):
        path = PREFIX + "/phase/1"
        r = self.client.get(path, headers=self.headers, base_url=self.base)
        csrf = re.search('name=csrf value="([^"]+)', r.text)[1]
        for origin, key, status in [
            (self.base, csrf, 403),
            (ORIGIN, "bad", 403),
            (ORIGIN, csrf, 303),
        ]:
            r = self.client.post(
                path,
                headers=dict(self.headers, Origin=origin),
                base_url=self.base,
                data=dict(action="test", role="personal", csrf=key),
            )
            self.assertEqual(r.status_code, status)
        self.assertEqual(r.location, path)
        self.lab.test.assert_called_once_with(1, "personal")

    def test_acl(self):
        root = "/run/credentials/twosides-lab.service"
        p = Path(root) / "vault"
        with patch.object(Path, "resolve", return_value=p), patch.object(
            Path, "is_file", return_value=True
        ), patch.object(Path, "stat") as stat, patch.object(
            Path, "read_bytes", return_value=b"fixture"
        ):
            stat.return_value.st_mode = 0o440
            self.assertEqual(
                read_secret(p, Path("/var/lib/example"), "vault", root), b"fixture"
            )
            for directory, mode in [(None, 0o440), (root, 0o444), (root, 0o460)]:
                stat.return_value.st_mode = mode
                with self.assertRaises(SystemExit):
                    read_secret(p, Path("/var/lib/example"), "vault", directory)

    def test_normal_files(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "key"
            p.write_bytes(b"fixture")
            p.chmod(0o600)
            self.assertEqual(read_secret(p, Path(d) / "state", "vault"), b"fixture")
            with self.assertRaises(SystemExit):
                read_secret(p, Path(d), "vault")

    def test_coexist(self):
        original = (
            "server_name x.30na.top;\n"
            + gateway.LAB_ROUTE
            + "    location = /projects/ { }"
        )
        config, html = gateway.prepare(original, "<ul></ul>")
        self.assertIn(gateway.ROUTE, config)
        self.assertIn(gateway.LAB_ROUTE, config)
        with patch.multiple(
            gateway,
            SLUG="trading-2sides-lab",
            URL=ORIGIN + PREFIX + "/",
            ROUTE=gateway.LAB_ROUTE,
        ):
            a = gateway.prepare(config, html)
            self.assertEqual(a, gateway.prepare(*a))
            self.assertEqual(a[1].count("href="), 2)
