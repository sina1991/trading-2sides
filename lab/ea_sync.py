"""Private Wine FILE_COMMON mailbox. No socket, passwords or Python personal sends."""
import hashlib
import math
import os
from pathlib import Path
import secrets
import stat as file_stat
import time

from .engine import require, OPPOSITE


def fingerprint(login):
    return hashlib.sha256(login.encode("ascii")).hexdigest()


class Mailbox:
    def __init__(self, path, clock=time.time):
        self.root = Path(path)
        self.clock = clock
        require(self.root.is_absolute() and not self.root.is_symlink()
                and self.root.is_dir() and self.root.stat().st_uid == os.getuid()
                and self.root.stat().st_mode & 0o077 == 0)

    def file(self, phase, name):
        require(phase in (1, 2, 3))
        return self.root / f"p{phase}-{name}"

    def read(self, i, name, ttl=None):
        path = self.file(i, name)
        try:
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
                stat = os.fstat(f.fileno())
                if not file_stat.S_ISREG(stat.st_mode) or stat.st_uid != os.getuid():
                    return []
                if ttl is not None and not -.25 <= self.clock() - stat.st_mtime <= ttl:
                    return []
                data = f.read(1025)
            return data.decode("ascii").strip().split("|") if len(data) <= 1024 else []
        except (OSError, UnicodeError):
            return []

    def health(self, i, accounts):
        return {r: r in accounts and accounts[r]["server"] == "MetaQuotes-Demo"
                and self.read(i, r, 1.5) == ["TS15", fingerprint(accounts[r]["login"]), "READY"]
                for r in ("prop", "personal")}

    def ready(self, i, accounts):
        if not all(self.health(i, accounts).values()):
            raise ValueError("EA_OFFLINE")

    def exit_metrics(self, i, stamp):
        cmd = self.read(i, "cmd")
        row = self.read(i, "exit")
        if (len(cmd) != 16 or cmd[4] != str(stamp) or len(row) != 4
                or row[:2] != [cmd[1], "SENT"] or not all(v.isdecimal() for v in row[2:])):
            return {}
        return {"relay": int(row[2]), "response": int(row[3])}

    def follow(self, i, accounts, prop, intent, cancelled):
        self.ready(i, accounts)
        stamp = prop["deadline"] - 60
        require(type(stamp) is int and stamp <= self.clock() < stamp + 60)
        for role, p in (("prop", prop), ("personal", intent)):
            require(p["id"] == f"{i}:{stamp}:{role}" and p["role"] == role
                    and p["symbol"] == "XAUUSD" and p["deadline"] == stamp + 60
                    and math.isfinite(p["volume"]) and p["volume"] > 0)
        require(intent["side"] == OPPOSITE[prop["side"]] and "sl" not in intent and "tp" not in intent)
        require(all(type(prop[k]) is int and prop[k] > 0 for k in ("position", "order_id", "deal")))
        nonce = secrets.token_hex(12)
        # One outstanding pair per phase. The EAs retain the last command across restarts.
        fields = ["TS15", nonce, fingerprint(accounts["prop"]["login"]),
                  fingerprint(accounts["personal"]["login"]), stamp, prop["position"],
                  prop["order_id"], prop["deal"], prop["side"], prop["volume"],
                  prop["stop_price"], prop["target_price"], intent["volume"],
                  intent["deviation"], intent["balance"], min(stamp+60, int(self.clock())+3)]
        tmp = self.file(i, nonce + ".tmp")
        try:
            with tmp.open("xb") as f:
                f.write("|".join(map(str, fields)).encode("ascii"))
                f.flush()
                os.fsync(f.fileno())
            require(not cancelled() and self.clock() < fields[-1])
            os.replace(tmp, self.file(i, "cmd"))
        finally:
            tmp.unlink(missing_ok=True)
        end = time.monotonic() + 5
        while time.monotonic() < end:
            row = self.read(i, "ack")
            if row[:1] == [nonce]:
                if len(row) != 11 or row[1] != "FILLED":
                    return dict(state="unconfirmed", reason="EA_ENTRY_REVIEW")
                _, _, position, order, deal, volume, price, entry, elapsed, ipc, side = row
                require(side == intent["side"] and float(volume) == intent["volume"]
                        and 0 < float(price) < math.inf and int(entry) > 0
                        and 0 <= int(ipc) <= 500 and int(elapsed) >= 0)
                return dict(state="filled", evidence="ea_deal", id=intent["id"], side=side,
                            position=int(position), order_id=int(order), deal=int(deal),
                            volume=float(volume), price=float(price), entry_ms=int(entry),
                            duration_ms=int(elapsed), ipc_ms=int(ipc), code=10009)
            time.sleep(.01)
        return dict(state="unconfirmed", reason="EA_ACK_TIMEOUT")
