"""Broker-backed phase state machine, isolated from the simulator and paper ledger."""

import json, math, os, subprocess, threading, time
from pathlib import Path
from .engine import Lab, ROLES, OPPOSITE, require
from . import feeds


def call(i, role, c, op, p):
    slot = f"MT5_{i}_{role.upper()}"
    path = os.environ[slot]
    require(
        path
        and sum(
            path.casefold() == os.environ.get(f"MT5_{j}_{r.upper()}", "").casefold()
            for j in (1, 2, 3)
            for r in ROLES
        )
        == 1
    )
    cmd = json.loads(os.environ["MT5_READER_CMD"])
    require(isinstance(cmd, list) and cmd[-1] == "reader.py")
    if op == "probe":
        # Match the installer's working Wine -c invocation. Only trusted static
        # source goes on the command line, never account data or credentials.
        source = Path(__file__).with_name("snapshot.py").read_text(encoding="utf-8")
        with os.fdopen(os.memfd_create("probe"), "w+b") as output, \
                os.fdopen(os.memfd_create("diagnostic"), "w+b") as errors:
            result = subprocess.run(
                cmd[:-1] + ["-c", source],
                input=json.dumps([path, c]).encode() + b"\n",
                cwd=Path.home(), stdout=output, stderr=errors, timeout=50,
            )
            if result.returncode:
                errors.seek(0)
                data = errors.read(16384).lower()
                for marker, label in (
                    (b"permission denied", "WINE_PERMISSION"),
                    (b"could not load kernel32", "WINE_KERNEL"),
                    (b"failed to open", "WINE_PATH"),
                    (b"cannot open display", "WINE_DISPLAY"),
                    (b"fatal python error", "PYTHON_STARTUP"),
                    (b"syntaxerror", "PYTHON_SYNTAX"),
                    (b"importerror", "PYTHON_IMPORT"),
                    (b"modulenotfounderror", "PYTHON_MODULE"),
                ):
                    if marker in data:
                        raise ProbeFailure(label)
                result.check_returncode()
            output.seek(0)
            return json.loads(output.read(8192))
    result = subprocess.run(
        cmd[:-1] + ["mt5_worker.py"],
        input=json.dumps([path, c, op, p]).encode() + b"\n",
        cwd=Path(__file__).parent,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=25,
        check=False,
    )
    if result.returncode == 2:
        raise ValueError("MT5 identity or contract mismatch")
    result.check_returncode()
    return json.loads(result.stdout)


class ProbeFailure(Exception):
    pass


def probe_error(exc):
    if isinstance(exc, ProbeFailure):
        return exc.args[0]
    if isinstance(exc, subprocess.TimeoutExpired):
        return "WINE_TIMEOUT"
    if isinstance(exc, subprocess.CalledProcessError):
        return {2: "WORKER_VALIDATION", 3: "MODULE_IMPORT", 4: "WORKER_INPUT",
                5: "WORKER_OUTPUT", 6: "MT5_CALL"}.get(exc.returncode, f"WORKER_EXIT {exc.returncode}")
    if isinstance(exc, KeyError):
        return "SLOT_CONFIG"
    if isinstance(exc, OSError):
        return "WINE_LAUNCH"
    return "INVALID_RESPONSE"


class Direct(Lab):
    direct = True

    def __init__(self, path, key, transport=call, clock=time.time, source=feeds.chart):
        self.transport = transport
        self.source = source
        self.start_guard = threading.Lock()
        super().__init__(path, key, clock=clock)

    def check(self, i, s, role):
        require(role in ROLES and role in s["accounts"])
        c = s["accounts"][role]
        old = s["quotes"].get(role, {})
        try:
            q = self.transport(i, role, c, "snapshot", {})
            require(
                q["connected"] is True
                and str(q["login"]) == c["login"]
                and q["server"] == c["server"]
            )
            require(
                q["currency"]
                and all(math.isfinite(q[k]) for k in ("balance", "equity"))
            )
            info = {k: q[k] for k in ("balance", "equity", "currency")}
            info.update(connected=True, since=old.get("since", self.clock()))
        except Exception as exc:
            info = dict(connected=False)
            if getattr(self, "probe", False):
                info["diagnostic"] = probe_error(exc)
        s["quotes"][role] = dict(info, checked=self.clock())
        return info["connected"]

    def amount_fields(self, role):
        return ["volume", "sl"] if role == "prop" else ["volume"]

    def start(self, i, settings, day):
        with self.start_guard, self.lock[i]:
            s = self.load(i)
            require(s["status"] == "setup")
            require(all(s["quotes"].get(r, {}).get("connected") for r in ROLES))

            def ids(st):
                return {
                    (c["server"].casefold(), c["login"])
                    for c in st["accounts"].values()
                }

            for j in (1, 2, 3):
                other = self.load(j)
                if (
                    i != j
                    and other["status"] != "setup"
                    and other["status"] not in ("passed", "ended", "exhausted")
                ):
                    require(not ids(other).intersection(ids(s)))
            try:
                # A probe must never consume a signal or submit a request.
                chart = self.source()
                require(len(chart["candles"]) >= 3)
                feeds.signal(chart, self.clock())
                for r in ROLES:
                    require(
                        self.transport(
                            i,
                            r,
                            s["accounts"][r],
                            "ready",
                            {"symbol": settings[r]["symbol"].strip()},
                        )["state"]
                        == "ready"
                    )
            except Exception:
                self.save(i, s, "start blocked: check HPR, symbol and open exposure")
                raise ValueError("preflight failed") from None
            super().start(i, settings, day)

    def settle(self, *args, **kwargs):
        raise ValueError("only verified closes")

    def request(self, i, s, r, op, p):
        s["stage"] = r + " " + op
        return self.transport(i, r, s["accounts"][r], op, p)

    def order(self, i, s, r, op, p):
        require(not self.cancel[i].is_set())
        s["status"] = r + "_pending"
        self.save(i, s, r + " " + op + " reserved")
        require(not self.cancel[i].is_set())
        ack = self.request(i, s, r, op, p)
        s["pair"][r][op] = {
            k: ack[k]
            for k in ("code", "order_id", "deal", "position", "volume")
            if k in ack
        }
        require(ack["state"] in ("filled", "partial", "unconfirmed", "open", "closed"))
        s["pair"][r]["result"] = ack["state"]
        self.save(i, s, r + " " + op + " " + ack["state"])
        return ack

    def intent(self, i, s, r, side):
        p = dict(
            s["settings"][r],
            side=side,
            role=r,
            id=f"{i}:{s['last']}:{r}",
            deadline=s["last"] + 60,
            balance=s["quotes"][r]["balance"],
        )
        if r == "prop":
            p["tp"] = round(s["target"] - p["balance"], 2)
            require(p["tp"] > 0)
        else:
            # A stale form or prior configuration must never attach a bracket.
            p.pop("sl", None)
            p.pop("tp", None)
        return p

    def enter(self, i, s, stamp, side):
        require(s["count"] < 5 and s["losses"] < 2)
        s.update(last=stamp, pair={}, count=s["count"] + 1)
        for r in ROLES:
            p = self.intent(i, s, r, OPPOSITE[side] if r == "prop" else side)
            require(self.request(i, s, r, "check", p)["state"] == "ready")
        for r in ROLES:
            if r == "personal":
                prop = s["pair"]["prop"]["receipt"]
                require(self.request(i, s, "prop", "status", prop)["state"] == "open")
                side = prop["side"]
            p = self.intent(i, s, r, OPPOSITE[side])
            require(self.clock() < p["deadline"])
            s["pair"][r] = dict(intent=p)
            ack = self.order(i, s, r, "open", p)
            require(
                ack["state"] == "filled"
                and all(ack[k] == p[k] for k in ("id", "side", "volume"))
            )
            fields = ["position", "order_id", "deal"]
            if r == "prop":
                fields.extend(["stop_price", "target_price"])
            receipt = {k: ack[k] for k in fields}
            require(all(math.isfinite(x) and x > 0 for x in receipt.values()))
            s["pair"][r]["receipt"] = dict(p, **receipt)
            self.save(i, s, r + " confirmed")
        s["status"] = "paired"
        self.save(i, s, "paired")
        # Prop may have exited during the personal fill.
        self.monitor(i, s)

    def monitor(self, i, s):
        pair = s["pair"]
        # No HPR dependency or balance polling before a time-critical exit.
        try:
            prop = self.request(i, s, "prop", "status", pair["prop"]["receipt"])
            personal = self.request(
                i, s, "personal", "status", pair["personal"]["receipt"]
            )
        except (OSError, subprocess.SubprocessError):
            # Only retry observations, never a submission with unknown outcome.
            if not s.get("exit_only"):
                s["quotes"][s["stage"].split()[0]]["connected"] = False
                s["exit_only"] = True
                s["reason"] = "status unavailable: exit monitoring only"
                self.save(i, s, s["reason"])
            return
        if prop["state"] == "open":
            s["stage"] = "personal closed first"
            require(personal["state"] == "open")
            if self.clock() - min(s["quotes"][r]["checked"] for r in ROLES) >= 15:
                ok = [self.check(i, s, r) for r in ROLES]
                if not all(ok):
                    s.update(
                        exit_only=True, reason="connection lost: exit monitoring only"
                    )
                self.save(i, s)
            return
        require(prop["state"] == "closed")
        if personal["state"] == "open":
            personal = self.order(
                i, s, "personal", "close", pair["personal"]["receipt"]
            )
        require(personal["state"] == "closed")
        if s.get("exit_only"):
            self.halt(i, s, "exit confirmed after interruption")
            return
        s["stage"] = "exit chronology"
        require(personal["closed_at"] >= prop["closed_at"])
        s["stage"] = "balance reconciliation"
        if not self.refresh(i, s):
            return
        for r, result in zip(ROLES, (prop, personal)):
            require(math.isfinite(result["net"]))
            pair[r]["net"] = result["net"]
            require(
                abs(
                    s["quotes"][r]["balance"]
                    - pair[r]["intent"]["balance"]
                    - result["net"]
                )
                < 0.005
            )
        pnl = prop["net"]
        reason = prop["reason"]
        if not ((reason == "sl" and pnl < 0) or (reason == "tp" and pnl > 0)):
            self.halt(i, s, "both closed: verify prop exit reason")
            return
        s["pnl"] = round(s["quotes"]["prop"]["balance"] - s["base"], 2)
        s["personal_pnl"] = round(
            s["quotes"]["personal"]["balance"] - s["personal_base"], 2
        )
        s["day_pnl"] = round(s["day_pnl"] + pnl, 2)
        s["losses"] += int(pnl < 0)
        if s["quotes"]["personal"]["balance"] <= 0:
            state = "exhausted"
        elif s["quotes"]["prop"]["balance"] >= s["target"]:
            state = "passed"
        elif reason == "tp":
            self.halt(i, s, "TP below target")
            return
        elif (
            s["count"] >= 5
            or s["pnl"] <= -s["base"] * 0.10
            or s["day_pnl"] <= -s["base"] * 0.05
        ):
            state = "ended"
        elif s["losses"] >= 2:
            state = "day_limit"
        else:
            state = "armed"
        s.setdefault("closed", []).append(pair)
        s.update(status=state, pair={}, armed_at=self.clock())
        self.save(i, s, "verified close " + reason)

    def step(self, i, source=None):
        with self.lock[i]:
            s = self.load(i)
            if s["status"] not in ("armed", "paired"):
                return
            try:
                if s["status"] == "paired":
                    self.monitor(i, s)
                    return
                if not self.refresh(i, s):
                    return
                self.save(i, s)
                s["stage"] = "balance mismatch"
                for role, base, net in [
                    ("prop", "base", "pnl"),
                    ("personal", "personal_base", "personal_pnl"),
                ]:
                    require(
                        abs(s["quotes"][role]["balance"] - s[base] - s[net]) < 0.005
                    )
                s["stage"] = "HPR"
                hit = feeds.signal((source or self.source)(), self.clock())
                if hit and hit[0] > max(s["last"], s["armed_at"]):
                    s["stage"] = "risk limit"
                    loss = s["settings"]["prop"]["sl"]
                    require(
                        s["day_pnl"] - loss >= -s["base"] * 0.05
                        and s["pnl"] - loss >= -s["base"] * 0.10
                    )
                    self.enter(i, s, *hit)
            except Exception:
                self.halt(i, s, "review: " + s.get("stage", "unknown"))
