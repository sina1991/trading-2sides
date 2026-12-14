"""Single operator paper runtime. Durable reservation before each simulated fill."""

import json
import sqlite3
import time
import math
import threading
from datetime import date
from cryptography.fernet import Fernet
from . import feeds

ROLES = ("prop", "personal")
OPPOSITE = {"BUY": "SELL", "SELL": "BUY"}
ACTIVE = {"armed", "prop_pending", "personal_pending", "paired"}


def require(ok):
    if not ok:
        raise ValueError("invalid transition")


class Paper:
    def fill(self, intent):
        return {
            "state": "filled",
            "id": intent["id"],
            "volume": intent["volume"],
            "side": intent["side"],
        }


def initial():
    return dict(
        status="setup",
        accounts={},
        quotes={},
        settings={},
        count=0,
        losses=0,
        last=0,
        history=[],
        day="",
        pair={},
        pnl=0,
        reason="",
    )


class Lab:
    def __init__(
        self, path, key, reader=feeds.read_account, adapter=None, clock=time.time
    ):
        self.lock = {i: threading.RLock() for i in (1, 2, 3)}
        self.cancel = {i: threading.Event() for i in self.lock}
        self.db_lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.vault = Fernet(key)
        self.reader, self.adapter, self.clock = reader, adapter or Paper(), clock
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS phases(id INTEGER PRIMARY KEY, payload BLOB)"
        )
        for i in (1, 2, 3):
            s = self.load(i)
            s["quotes"] = {}
            if s["status"] in ACTIVE:
                self.halt(i, s, "restart")
            else:
                self.save(i, s)

    def load(self, i):
        require(i in (1, 2, 3))
        with self.db_lock:
            row = self.db.execute(
                "SELECT payload FROM phases WHERE id=?", (i,)
            ).fetchone()
        return json.loads(self.vault.decrypt(row[0])) if row else initial()

    def save(self, i, s, event=None):
        if event:
            s["history"].append([int(self.clock()), event])
        with self.db_lock, self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO phases VALUES(?,?)",
                (i, self.vault.encrypt(json.dumps(s, allow_nan=False).encode())),
            )

    def halt(self, i, s, reason):
        s.update(status="review", reason=reason)
        self.save(i, s, reason)

    def public(self, i):
        with self.lock[i]:
            s = self.load(i)
            for role, c in s["accounts"].items():
                s["accounts"][role] = dict(
                    server=c["server"],
                    number="••••" + c["login"][-4:] if len(c["login"]) > 4 else "••••",
                )
                q = s["quotes"].get(role)
                if q and not 0 <= self.clock() - q["checked"] < 90:
                    q["connected"] = False
            return s

    def register(self, i, role, login, server, password):
        with self.lock[i]:
            s = self.load(i)
            require(
                s["status"] == "setup"
                and role in ROLES
                and login.isascii()
                and login.isdecimal()
                and str(int(login)) == login
                and 0 < int(login) < 2**63
                and server.strip() == server
                and 0 < len(server) <= 128
                and server.isprintable()
                and 0 < len(password) <= 512
            )
            for other, c in s["accounts"].items():
                require(
                    other == role
                    or (login, server.casefold())
                    != (c["login"], c["server"].casefold())
                )
            s["accounts"][role] = dict(login=login, server=server, password=password)
            s["quotes"].pop(role, None)
            self.save(i, s, role + " registered")

    def check(self, i, s, role):
        require(role in ROLES and role in s["accounts"])
        c = s["accounts"][role]
        old = s["quotes"].get(role, {})
        try:
            q = feeds.validated(c, self.reader(i, role, c.copy()))
            if old.get("connected") and old["kind"] != q["kind"]:
                raise ValueError()
            q.update(
                connected=True,
                since=old["since"] if old.get("connected") else self.clock(),
            )
        except Exception:
            q = {"connected": False}
        q["checked"] = self.clock()
        s["quotes"][role] = q
        return q["connected"]

    def test(self, i, role):
        with self.lock[i]:
            s = self.load(i)
            ok = self.check(i, s, role)
            if not ok and s["status"] in ACTIVE:
                self.halt(i, s, role + " disconnected")
            else:
                self.save(i, s, role + (" connected" if ok else " disconnected"))
            return ok

    def refresh(self, i, s):
        checks = [self.check(i, s, r) for r in ROLES]
        if not all(checks):
            self.halt(i, s, "disconnected")
            return False
        return True

    def amount_fields(self, role):
        return ["volume", "sl"] + (["tp"] if role == "personal" else [])

    def start(self, i, settings, day):
        with self.lock[i]:
            s = self.load(i)
            require(
                s["status"] == "setup" and date.fromisoformat(day).isoformat() == day
            )
            require(all(s["quotes"].get(r, {}).get("connected") for r in ROLES))
            clean = {}
            for r in ROLES:
                cfg = settings[r]
                keys = self.amount_fields(r)
                clean[r] = {k: float(cfg[k]) for k in keys}
                require(all(math.isfinite(x) and x > 0 for x in clean[r].values()))
                require(cfg["symbol"].strip() and len(cfg["symbol"]) <= 48)
                clean[r]["symbol"] = cfg["symbol"].strip()
                clean[r]["deviation"] = int(cfg["deviation"])
                require(clean[r]["deviation"] >= 0)
            for r in ROLES:
                if not self.check(i, s, r):
                    self.save(i, s, "connection failed")
                    raise ValueError("connection failed")
            base = s["quotes"]["prop"]["balance"]
            require(base > 0 and s["quotes"]["personal"]["balance"] > 0)
            target = s.get("reference_target", round(base * (1 + (8, 5, 6)[i - 1] / 100), 2))
            require(target > base)
            s.update(
                settings=clean,
                status="armed",
                day=day,
                base=base,
                target=target,
                personal_base=s["quotes"]["personal"]["balance"],
                personal_pnl=0,
                day_pnl=0,
                armed_at=self.clock(),
            )
            self.save(i, s, "started")

    def stop(self, i):
        self.cancel[i].set()
        with self.lock[i]:
            s = self.load(i)
            if s["status"] == "review":
                return
            if s["status"] not in ACTIVE and s["status"] != "day_limit":
                self.cancel[i].clear()
                raise ValueError("not active")
            self.halt(i, s, "operator stop")

    def step(self, i, source=feeds.chart):
        with self.lock[i]:
            s = self.load(i)
            if s["status"] not in ("armed", "paired"):
                return
            if not self.refresh(i, s):
                return
            self.save(i, s)
            if s["status"] == "paired":
                return
            try:
                payload = source()
                hit = feeds.signal(payload, self.clock())
            except Exception:
                self.halt(i, s, "HPR unavailable")
                return
            if not hit:
                return
            stamp, side = hit
            if (
                stamp <= max(s["last"], s["armed_at"])
                or s["count"] >= 5
                or s["losses"] >= 2
            ):
                return
            s.update(last=stamp, pair={}, count=s["count"] + 1)
            for role in ROLES:
                if role == "personal":
                    if not self.refresh(i, s):
                        return
                    side = s["pair"]["prop"]["receipt"]["side"]
                if self.cancel[i].is_set():
                    self.halt(i, s, "operator stop")
                    return
                intent = dict(
                    s["settings"][role],
                    id=f"{i}:{stamp}:{role}",
                    side=OPPOSITE[side],
                    order="market",
                )
                if role == "prop":
                    intent["tp"] = round(s["target"] - s["base"] - s["pnl"], 2)
                s["pair"][role] = {"intent": intent}
                s["status"] = role + "_pending"
                self.save(i, s, role + " reserved")
                try:
                    ack = self.adapter.fill(intent.copy())
                    state = ack["state"]
                    require(state in ("filled", "partial", "rejected", "disconnected"))
                    s["pair"][role]["result"] = state
                    if (
                        state == "partial"
                        and type(ack.get("volume")) in (int, float)
                        and math.isfinite(ack["volume"])
                    ):
                        s["pair"][role]["reported_volume"] = ack["volume"]
                    if state != "filled":
                        self.halt(i, s, role + " " + state)
                        return
                    require(all(ack[k] == intent[k] for k in ("id", "side", "volume")))
                    s["pair"][role]["receipt"] = {
                        k: ack[k] for k in ("id", "side", "volume")
                    }
                except Exception:
                    self.halt(i, s, role + " uncertain")
                    return
                self.save(i, s, role + " filled")
            if self.cancel[i].is_set():
                self.halt(i, s, "operator stop")
                return
            s["status"] = "paired"
            self.save(i, s, "paired")

    def settle(self, i, outcome, personal_net, pair_id):
        # Manual paper evidence only. Never infer a close from a balance change.
        with self.lock[i]:
            s = self.load(i)
            require(
                s["status"] == "paired"
                and outcome in ("W", "L")
                and math.isfinite(personal_net)
            )
            require(s["pair"]["prop"]["receipt"]["id"] == pair_id)
            if not self.refresh(i, s):
                return
            prop = s["pair"]["prop"]["intent"]
            net = prop["tp"] if outcome == "W" else -prop["sl"]
            s["pnl"] = round(s["pnl"] + net, 2)
            s["personal_pnl"] = round(s["personal_pnl"] + personal_net, 2)
            s["day_pnl"] = round(s["day_pnl"] + net, 2)
            s["losses"] += int(outcome == "L")
            if s["personal_base"] + s["personal_pnl"] <= 0:
                state = "exhausted"
            elif outcome == "W":
                state = "passed"
            elif (
                s["pnl"] <= -s["base"] * 0.1
                or s["day_pnl"] <= -s["base"] * 0.05
                or s["count"] >= 5
            ):
                state = "ended"
            elif s["losses"] >= 2:
                state = "day_limit"
            else:
                state = "armed"
            s.setdefault("closed", []).append(
                dict(pair=s["pair"], result=outcome, personal_net=personal_net)
            )
            s.update(status=state, pair={}, armed_at=self.clock())
            self.save(i, s, "closed " + outcome)

    def next_day(self, i, day):
        with self.lock[i]:
            s = self.load(i)
            require(
                s["status"] in ("day_limit", "armed")
                and date.fromisoformat(day) > date.fromisoformat(s["day"])
            )
            if not self.refresh(i, s):
                return
            s.update(
                day=day, day_pnl=0, losses=0, status="armed", armed_at=self.clock()
            )
            self.save(i, s, "day confirmed")
