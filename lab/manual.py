"""One user-requested demo pair at a time. Never runs HPR or advances a phase."""
import hashlib
import json
import math
import os
from pathlib import Path
import secrets
import subprocess
from .broker import run_snapshot
from .engine import ROLES, OPPOSITE, require
from .monitor import Monitor
from .probe import terminal_count


def demo_call(role, identity, op, payload):
    if terminal_count(1, role) != 1:
        raise ConnectionError()
    terminal = os.environ["MT5_1_" + role.upper()]
    require(terminal == "C:\\" + role.capitalize() + "\\terminal64.exe")
    cmd = json.loads(os.environ["MT5_READER_CMD"])
    require(cmd[-1] == "reader.py")
    source = Path(__file__).with_name("mt5_worker.py").read_text(encoding="utf-8")
    return run_snapshot(cmd[:-1] + ["-c", source], [terminal, identity, op, payload], timeout=16)


class Manual(Monitor):
    manual = True

    def __init__(self, path, key, transport=demo_call):
        super().__init__(path, key)
        self.send_demo = transport
        self.recovery_due = {}
        self.pins = {r:os.environ["DEMO_" + r.upper() + "_SHA"] for r in ROLES}
        s = self.load(1)
        if s.get("trial", {}).get("state") in ("requested", "sending", "closing"):
            s["trial"].update(state="review", review_reason="interrupted")
            self.save(1, s, "manual interrupted: inspect both terminals")

    @staticmethod
    def locked(s):
        return s.get("trial",{}).get("state") in ("requested","sending","paired","closing","review")

    def toggle(self, i, enabled, ticket):
        with self.lock[i]:
            require(i != 1 or not self.locked(self.load(i)))
            super().toggle(i, enabled, ticket)

    def identity(self, s, role):
        c = s["accounts"][role]
        require(c["server"] == "MetaQuotes-Demo" and
                hashlib.sha256(c["login"].encode()).hexdigest() == self.pins[role])
        return dict(login=c["login"], server=c["server"], role=role, manual_demo=True)

    def submit(self, side, ticket, sl, tp, deviations):
        with self.lock[1]:
            s = self.load(1)
            require(self.enabled(1,s) and not self.locked(s) and ticket == self.tokens[1]
                    and side in OPPOSITE and not s.get("monitor_holds"))
            require(all(math.isfinite(x) and x > 0 for x in (sl,tp)))
            for r in ROLES:
                self.identity(s,r)
                q = s["quotes"].get(r,{})
                require(q.get("connected") and q.get("samples",0) >= 3 and
                        0 <= self.clock()-q["checked"] < 45 and q["currency"] == "USD"
                        and 0 <= deviations[r] < 2**31)
            require(s["accounts"]["prop"]["login"] != s["accounts"]["personal"]["login"])
            if "trial" in s:
                s["trial_history"] = (s.get("trial_history", []) + [s["trial"]])[-20:]
            self.tokens[1] = secrets.token_hex(16)
            self.generation += 1
            s["trial"] = dict(id=secrets.token_hex(8), state="requested", side=side,
                              sl=sl, tp=tp, deviation=deviations, deadline=self.clock()+60,
                              legs={}, created=self.clock())
            self.save(1,s,"manual requested " + side)

    def reconcile(self, pair_id, *, release=False):
        with self.lock[1]:
            s = self.load(1)
            t = s["trial"]
            require(self.enabled(1, s) and not self.running and t["id"] == pair_id
                    and t["state"] == "review"
                    and s["accounts"]["prop"]["login"] != s["accounts"]["personal"]["login"])
            if release:
                require(t.get("inspection", {}).get("empty") is True)
            rows = {}
            for role in ROLES:
                try:
                    row = self.send_demo(role, self.identity(s, role), "inspect", {})
                    require(row["state"] == "observed" and isinstance(row["positions"], list)
                            and type(row["pending"]) is int and row["pending"] >= 0)
                    rows[role] = row
                except Exception:
                    rows[role] = {"state": "unknown"}
                rows[role]["checked"] = self.clock()
            empty = all(row.get("positions") == [] and row.get("pending") == 0
                        for row in rows.values())
            t["inspection"] = dict(accounts=rows, empty=empty)
            if release and empty:
                t["state"] = "reconciled"
                s["quotes"] = {}
                self.tokens[1] = secrets.token_hex(16)
                self.generation += 1
                self.due.clear()
            self.save(1, s, "manual inspection " + t["state"])

    def close_pair(self, pair_id):
        with self.lock[1]:
            s = self.load(1)
            t = s["trial"]
            require(t["id"] == pair_id and t["state"] == "paired")
            t["close_requested"] = True
            self.save(1,s,"manual close requested")

    def persist(self, s, event=None):
        with self.lock[1]:
            t = s["trial"]
            current = self.load(1)["trial"]
            require(current["id"] == t["id"])
            if current.get("close_requested"):
                t["close_requested"] = True
            self.save(1,s,event)

    def invoke(self, s, r, op, payload):
        t = s["trial"]
        t["stage"] = r + " " + op
        leg = t["legs"][r]
        if op in ("open","close"):
            require(op not in leg)
            leg[op] = {"state":"reserved"}
            t["state"] = "sending" if op=="open" else "closing"
            self.persist(s, t["stage"] + " reserved")
        identity = self.identity(s,r)
        if op == "status" and t["state"] == "paired" and self.send_demo is demo_call:
            # After reboot use the existing read-only probe to revive a missing slot.
            # Never switch a running terminal or use recovery to resend a trade.
            if terminal_count(1,r) == 0:
                if self.clock() < self.recovery_due.get(r,0):
                    raise ConnectionError()
                self.recovery_due[r] = self.clock() + 120
                if not self.check(1,s,r):
                    raise ConnectionError()
        result = self.send_demo(r, identity, op, payload)
        if op in ("open","close"):
            leg[op] = result
            self.persist(s, t["stage"] + " " + result["state"])
        return result

    def enter_trial(self, s):
        t = s["trial"]
        for r in ROLES:
            p = dict(id=t["id"]+"-"+r, role=r, volume=0.01, symbol="XAUUSD",
                     side=t["side"] if r=="prop" else OPPOSITE[t["side"]],
                     deadline=t["deadline"], balance=s["quotes"][r]["balance"],
                     deviation=t["deviation"][r])
            if r=="prop":
                p.update(sl=t["sl"],tp=t["tp"])
            t["legs"][r] = {"intent":p}
            preflight = self.invoke(s,r,"check",p)
            t["stage"] += " " + preflight["state"]
            require(preflight["state"] == "ready")
        for r in ROLES:
            leg = t["legs"][r]
            p = leg["intent"]
            if r=="personal":
                prop = t["legs"]["prop"]["receipt"]
                require(self.invoke(s,"prop","status",prop)["state"]=="open")
                require(p["side"] == OPPOSITE[prop["side"]])
            require(self.clock() < t["deadline"])
            ack = self.invoke(s,r,"open",p)
            require(ack["state"]=="filled" and all(ack[k]==p[k] for k in ("side","id","volume")))
            keys = ["position","deal","order_id","price","sent_ms","duration_ms"]
            if r=="prop":
                keys += ["stop_price","target_price"]
            receipt = {k:ack[k] for k in keys}
            require(all(math.isfinite(x) and x>0 for k,x in receipt.items() if k!="duration_ms"))
            leg["receipt"] = dict(p, **receipt)
            self.persist(s,r+" demo fill confirmed")
        a,b = [t["legs"][r]["open"] for r in ROLES]
        t["request_to_prop_ms"] = a["sent_ms"] - round(t["created"] * 1000)
        if a.get("entry_ms") and b.get("entry_ms"):
            t["entry_gap_ms"] = b["entry_ms"] - a["entry_ms"]
        t.update(state="paired",price_gap=round(b["price"]-a["price"],8),
                 delay_ms=b["sent_ms"]-a["sent_ms"])
        self.persist(s,"demo pair open")

    def follow(self,s):
        t = s["trial"]
        t.pop("warning", None)
        for r in ROLES:
            leg = t["legs"][r]
            p = leg["receipt"]
            result = self.invoke(s,r,"status",p)
            require(result["state"] in ("closed","open"))
            q = s["quotes"].setdefault(r, dict(since=self.clock(), currency="USD", samples=0))
            q.update(checked=self.clock(), connected=True,
                                  balance=result["balance"], equity=result["equity"])
            if result["state"] == "open" and (
                (r=="prop" and t.get("close_requested")) or
                (r=="personal" and t["legs"]["prop"]["status"]["state"]=="closed")
            ):
                result = self.invoke(s,r,"close",p)
                require(result["state"]=="closed")
            leg["status"] = result
        a,b = [t["legs"][r]["status"] for r in ROLES]
        if a["state"]=="open":
            require(b["state"]=="open")
            self.persist(s)
            return
        require(b["state"]=="closed")
        t.update(state="closed",exit_delay_ms=b["closed_at"]-a["closed_at"])
        s["quotes"] = {}
        self.due.clear()
        self.persist(s,"demo pair closed")

    def step(self,i):
        if i!=1:
            return super().step(i)
        with self.lock[i]:
            s = self.load(i)
            if not self.locked(s):
                return super().step(i)
            t = s["trial"]
            if t["state"] == "review":
                # Keep the existing read-only monitor alive without entering
                # enter_trial/follow. Never change the trial or release its lock.
                try:
                    for role in ROLES:
                        self.identity(s, role)
                except (KeyError, ValueError):
                    return
                return super().step(i)
            if self.running:
                return
        try:
            if t["state"]=="requested":
                self.enter_trial(s)
            require(t["state"]=="paired")
            self.follow(s)
        except Exception as exc:
            # Never repeat a possibly sent order. Only retry observation.
            if t["state"]=="paired" and (
                isinstance(exc,(OSError,subprocess.TimeoutExpired)) or
                isinstance(exc,subprocess.CalledProcessError) and exc.returncode == 6
            ):
                t["warning"] = "observation interrupted"
                self.persist(s)
                return
            attempted = any("open" in leg for leg in t["legs"].values())
            t["state"] = "review" if attempted else "blocked"
            t["review_reason"] = type(exc).__name__
            self.persist(s,"demo "+t["state"]+" "+t.get("stage","preflight"))
