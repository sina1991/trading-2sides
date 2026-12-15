from concurrent.futures import ThreadPoolExecutor
"""Broker-backed phase state machine, isolated from the simulator and paper ledger."""

import json, math, os, subprocess, threading, time
from pathlib import Path
from .engine import Lab, ROLES, OPPOSITE, require
from . import feeds
from .immediate import FeedPending, FeedRejected
from .phase_policy import PERSONAL_GUARD_MARGIN
from http.client import HTTPException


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
        return run_snapshot(cmd[:-1] + ["-c", source], [path, c])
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


def run_snapshot(command, payload, timeout=50, *, source=None):
    # Wine descendants can retain write handles. Wait only for Python, then
    # read its already flushed output without waiting for descendant EOF.
    import selectors
    data = json.dumps(payload).encode() + b"\n"
    if len(data) > 32768:
        raise ProbeFailure("WORKER_INPUT")
    if source is not None:
        # Keep the Windows command line short. The loader consumes the first
        # line; the worker reads the separate request from the same buffer.
        loader = (
            "import json,sys;"
            "exec(compile(json.loads(sys.stdin.buffer.readline()),'mt5_worker.py','exec'))"
        )
        command = [*command, "-c", loader]
        data = json.dumps(source).encode() + b"\n" + data
    with subprocess.Popen(command, cwd=Path.home(), stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          bufsize=0) as child, selectors.DefaultSelector() as sel:
        out, err = bytearray(), bytearray()
        for stream, target in ((child.stdout, out), (child.stderr, err), (child.stdin, None)):
            os.set_blocking(stream.fileno(), False)
            sel.register(stream, selectors.EVENT_WRITE if target is None else selectors.EVENT_READ, target)
        deadline = time.monotonic() + timeout
        try:
            while sel.get_map() or child.poll() is None:
                if time.monotonic() >= deadline:
                    raise subprocess.TimeoutExpired(command, timeout)
                done = child.poll() is not None
                ready = sel.select(0 if done else 0.1)
                if done and not ready:
                    break
                for key, _ in ready:
                    stream = key.fileobj
                    if stream is child.stdin:
                        try:
                            data = data[os.write(key.fd, data):]
                        except BrokenPipeError:
                            data = b""
                        if not data:
                            sel.unregister(stream)
                            stream.close()
                    else:
                        chunk = os.read(key.fd, 8192)
                        if chunk:
                            key.data.extend(chunk[:max(0, 16384 - len(key.data))])
                        else:
                            sel.unregister(stream)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
        if child.returncode:
            error = bytes(err).lower()
            for marker, label in (
                (b"init_sys_streams", "PYTHON_STDIO"),
                (b"init_fs_encoding", "PYTHON_ENCODING"),
                (b"init_import_site", "PYTHON_SITE"),
                (b"init_importlib", "PYTHON_IMPORTLIB"),
                (b"initconfig", "PYTHON_CONFIG"),
                (b"failed to get random", "PYTHON_RANDOM"),
                (b"permission denied", "WINE_PERMISSION"),
                (b"could not load kernel32", "WINE_KERNEL"),
                (b"failed to open", "WINE_PATH"),
                (b"cannot open display", "WINE_DISPLAY"),
                (b"fatal python error", "PYTHON_STARTUP"),
                (b"syntaxerror", "PYTHON_SYNTAX"),
                (b"importerror", "PYTHON_IMPORT"),
                (b"modulenotfounderror", "PYTHON_MODULE"),
            ):
                if marker in error:
                    raise ProbeFailure(label)
            raise subprocess.CalledProcessError(child.returncode, command)
        return json.loads(out)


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
    retry_feed = False

    def __init__(self, path, key, transport=call, clock=time.time, source=feeds.chart):
        self.transport = transport
        self.source = source
        self.start_guard = threading.Lock()
        super().__init__(path, key, clock=clock)

    def size_entry(self, i, state):
        pass

    def continues_next_session(self, i):
        return False

    def rollover_closed_pair(self, i, state):
        pass

    def entry_chart(self, state, source=None):
        return (source or self.source)()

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
            if getattr(self, "probe", False) or getattr(self, "chain", False):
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
                strategy = s.get("entry_strategy", "immediate")
                chart = self.entry_chart(s)
                require(len(chart["candles"]) >= (1 if strategy == "spike" else 3))
                feeds.signal(chart, self.clock(), strategy)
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
            except ProbeFailure:
                self.save(i, s, "start blocked: broker validation")
                raise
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
        requested_ms = time.time_ns() // 1_000_000
        started = time.monotonic_ns()
        ack = self.request(i, s, r, op, p)
        ack.update(dispatch_ms=requested_ms, round_trip_ms=round((time.monotonic_ns() - started) / 1e6, 3),
                   received_ms=time.time_ns() // 1_000_000)
        if op == "close" and r == "personal" and "prop_detected_ms" in s["pair"]:
            ack["detected_to_dispatch_ms"] = round((started - s["pair"]["prop_detected_ns"]) / 1e6, 3)
        s["pair"][r][op] = {
            k: ack[k]
            for k in ("code", "order_id", "deal", "position", "volume", "reason", "attempts", "duration_ms", "entry_ms", "evidence", "confirm_ms", "price", "sent_ms", "stop_price", "target_price", "quote", "worker_ms", "transport_ms", "queue_ms", "dispatch_ms", "round_trip_ms", "received_ms", "detected_to_dispatch_ms")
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
            # Ignore stale form brackets; derive the independent loss guard
            # from this trade's remaining prop target instead.
            p.pop("sl", None)
            p.pop("tp", None)
            prop = s["settings"]["prop"]
            remaining = round(s["target"] - s["quotes"]["prop"]["balance"], 2)
            p["expected_loss"] = round(remaining * p["volume"] / prop["volume"], 2)
            p["guard_margin"] = PERSONAL_GUARD_MARGIN
            p["guard_loss"] = round(p["expected_loss"] + p["guard_margin"], 2)
            require(math.isfinite(p["guard_loss"]) and p["guard_loss"] > 0)
        return p

    def enter(self, i, s, stamp, side):
        require(s["count"] < 5 and s["losses"] < 2)
        s.update(last=stamp, pair={"signal_ms": stamp * 1000,
                                   "signal_detected_ms": time.time_ns() // 1_000_000}, preflight={})
        s.pop("rollback_reserved", None)
        s["stage"] = "parallel preflight"
        with ThreadPoolExecutor(max_workers=2) as pool:
            pending = {
                role: pool.submit(self.transport, i, role, s["accounts"][role], "check",
                                  dict(self.intent(i, s, role, OPPOSITE[side] if role == "prop" else side),
                                       measure_margin=True))
                for role in ROLES
            }
            s["preflight"] = {role: future.result() for role, future in pending.items()}
        self.save(i, s)
        require(all(result["state"] == "ready" for result in s["preflight"].values()))
        s["count"] += 1
        self.save(i, s, "preflights ready")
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
            else:
                fields.append("stop_price")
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
            if prop["state"] == "closed":
                pair["prop_detected_ms"] = time.time_ns() // 1_000_000
                pair["prop_detected_ns"] = time.monotonic_ns()
                pair["prop"]["observation"] = prop
            else:
                personal = self.request(i, s, "personal", "status", pair["personal"]["receipt"])
        except (OSError, subprocess.SubprocessError, ProbeFailure):
            # Only retry observations, never a submission with unknown outcome.
            if not s.get("exit_only"):
                s["quotes"][s["stage"].split()[0]]["connected"] = False
                s["exit_only"] = True
                s["reason"] = "status unavailable: exit monitoring only"
                self.save(i, s, s["reason"])
            return
        if prop["state"] == "open":
            pair["prop"]["observation"] = prop
            pair["personal"]["observation"] = personal
            if personal["state"] == "closed" and personal.get("reason") == "sl" and pair["personal"]["receipt"].get("guard_loss"):
                s.update(exit_only=True, reason="personal guard closed: waiting for prop exit")
                s["stage"] = "personal guard closed"
                event = s["reason"] if not pair.get("guard_triggered") else None
                pair["guard_triggered"] = True
                self.save(i, s, event)
                return
            s["stage"] = "personal closed first"
            require(personal["state"] == "open")
            s["stage"] = "monitoring"
            if self.clock()-s.get("observed_at",0) >= 5:
                s["observed_at"] = self.clock()
                self.save(i,s)
            if self.clock() - min(s["quotes"][r]["checked"] for r in ROLES) >= 15:
                ok = [self.check(i, s, r) for r in ROLES]
                if not all(ok):
                    s.update(
                        exit_only=True, reason="connection lost: exit monitoring only"
                    )
                self.save(i, s)
            return
        require(prop["state"] == "closed")
        # Close checks the exact receipt and returns history alone if already flat.
        personal = self.order(i, s, "personal", "close", pair["personal"]["receipt"])
        require(personal["state"] == "closed")
        pair["personal"]["observation"] = personal
        pair.pop("prop_detected_ns", None)
        s["stage"] = "exit chronology"
        early_guard = (personal["closed_at"] < prop["closed_at"] and
                       pair["personal"]["receipt"].get("guard_loss") and
                       personal.get("reason") == "sl")
        require(personal["closed_at"] >= prop["closed_at"] or early_guard)
        if early_guard:
            pair["guard_triggered"] = True
            s["exit_only"] = True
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
        pair["day"] = s["day"]
        self.rollover_closed_pair(i, s)
        s["day_pnl"] = round(s["day_pnl"] + pnl, 2)
        s["losses"] += int(pnl < 0)
        if s["quotes"]["personal"]["balance"] <= 0:
            state = "exhausted"
        elif s["quotes"]["prop"]["balance"] >= s["target"]:
            state = "passed"
        elif reason == "tp" and not s.get("manual_entry"):
            self.halt(i, s, "TP below target")
            return
        elif (
            s["count"] >= 5
            or s["pnl"] <= -s["base"] * 0.10
            or (not self.continues_next_session(i) and s["day_pnl"] <= -s["base"] * 0.05)
        ):
            state = "ended"
        elif s["losses"] >= 2 or s["day_pnl"] <= -s["base"] * 0.05:
            state = "day_limit"
        else:
            state = "armed"
        s.setdefault("closed", []).append(pair)
        s.update(status=state, pair={}, armed_at=self.clock())
        if s.get("exit_only"):
            self.halt(i, s, "exit confirmed after interruption")
            return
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
                manual = s.get("manual_entry")
                if manual is not None:
                    hit = (int(self.clock()), OPPOSITE[manual["side"]])
                else:
                    s["stage"] = "HPR"
                    wait = s.get("feed_wait", {})
                    if self.clock() < wait.get("retry_at", 0):
                        return
                    try:
                        chart = self.entry_chart(s, source)
                    except FeedRejected as exc:
                        self.halt(i, s, "review: HPR · " + str(exc))
                        return
                    except (FeedPending, OSError, HTTPException) as exc:
                        if not (self.retry_feed or getattr(self, "chain", False)):
                            raise
                        code = str(exc) if isinstance(exc, FeedPending) else "NETWORK"
                        n = wait.get("attempts", 0) + 1
                        delay = 30 if code == "HTTP_429" else min(30, 2 ** min(n, 5))
                        s["feed_wait"] = dict(code=code, attempts=n, retry_at=self.clock()+delay)
                        self.save(i, s, "feed waiting " + code if code != wait.get("code") else None)
                        return
                    strategy = s.get("entry_strategy", "immediate")
                    try:
                        hit = feeds.signal(chart, self.clock(), strategy)
                    except (KeyError, TypeError, ValueError):
                        if not self.retry_feed:
                            raise
                        self.halt(i, s, "review: HPR · SIGNAL_CONTRACT")
                        return
                    if hit and strategy == "spike":
                        # enter() accepts the personal side. The prop follows the spike.
                        hit = (hit[0], OPPOSITE[hit[1]])
                    if s.pop("feed_wait", None):
                        self.save(i, s, "feed recovered")
                if hit and hit[0] > max(s["last"], s["armed_at"]):
                    s["stage"] = "risk limit"
                    self.size_entry(i, s)
                    loss = s["settings"]["prop"]["sl"]
                    if self.continues_next_session(i) and s["day_pnl"] - loss < -s["base"] * 0.05:
                        self.save(i, dict(s, status="day_limit"), "next entry exceeds daily loss limit")
                        return
                    require(
                        s["day_pnl"] - loss >= -s["base"] * 0.05
                        and s["pnl"] - loss >= -s["base"] * 0.10
                    )
                    self.enter(i, s, *hit)
            except Exception:
                # Roll back a confirmed uncovered prop only when no follower
                # submission occurred, or the broker definitively rejected it.
                # Unknown/partial sends must remain observation-only.
                pair = s.get("pair", {})
                follower = pair.get("personal", {})
                opening = follower.get("open", {})
                no_follower = not follower or (opening.get("code") in (10006, 10014, 10016, 10019)
                                               and opening.get("volume") == 0)
                prop = pair.get("prop", {})
                if no_follower and prop.get("receipt") and "close" not in prop and not s.get("rollback_reserved"):
                    s["rollback_reserved"] = True
                    self.save(i, s, "uncovered prop rollback reserved")
                    try:
                        receipt = dict(prop["receipt"], emergency_close=True)
                        observed = self.request(i, s, "prop", "status", receipt)
                        if observed["state"] == "open":
                            self.order(i, s, "prop", "close", receipt)
                    except Exception:
                        pass
                self.halt(i, s, "review: " + s.get("stage", "unknown"))
