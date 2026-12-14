"""Opt-in, independent three-phase account monitoring. No order path or signal consumption."""
import json
import os
from pathlib import Path
import secrets
from .broker import run_snapshot
import threading
import time
from .engine import ROLES, require
from .probe import Probe, terminal_count


def later(role, i=1):
    path = os.environ.get(f"MT5_{i}_" + role.upper())
    if not path or terminal_count(i, role) != 1:
        return False
    cmd = json.loads(os.environ["MT5_READER_CMD"])
    source = Path(__file__).with_name("defer_update.py").read_text(encoding="utf-8")
    return run_snapshot(cmd[:-1] + ["-c", source], path, timeout=12) is True


class Monitor(Probe):
    monitor = True
    interval = 15
    hard_errors = {"IDENTITY_MISMATCH", "DUPLICATE_TERMINAL", "MT5_INIT -6",
                   "TERMINAL_MISSING", "SLOT_CONFIG"}

    def __init__(self, path, key):
        super().__init__(path, key)
        self.running = set()
        self.due = {}
        self.generation = 0
        self.generations = {2: 0, 3: 0}

    @staticmethod
    def enabled(i, state):
        return (i in (1, 2, 3) and state["status"] == "setup"
                and state.get("monitoring") is True
                and all(r in state["accounts"] for r in ROLES))

    def public(self, i):
        with self.lock[i]:
            data = super().public(i)
            data["monitoring"] = self.enabled(i, data)
            data["polling"] = [r for r in ROLES if self.slot(i, r) in self.running]
            return data

    def toggle(self, i, enabled, ticket):
        with self.lock[i]:
            s = self.load(i)
            require(i in (1, 2, 3) and s["status"] == "setup" and i not in self.busy
                    and self.tokens[i] == ticket and type(enabled) is bool
                    and all(r in s["accounts"] for r in ROLES))
            if enabled:
                require(not any(self.slot(i, r) in self.running for r in ROLES))
            if i == 1:
                self.generation += 1
            else:
                self.generations[i] += 1
            self.tokens[i] = secrets.token_hex(16)
            for role in ROLES:
                self.due.pop(self.slot(i, role), None)
            s.update(monitoring=enabled, quotes={}, monitor_holds={})
            self.save(i, s, "monitor enabled" if enabled else "monitor paused")

    def register(self, i, *args, **kwargs):
        with self.lock[i]:
            require(not any(self.slot(i, r) in self.running for r in ROLES) and not self.enabled(i, self.load(i)))
            super().register(i, *args, **kwargs)

    def queue(self, i, *args, **kwargs):
        with self.lock[i]:
            require(not any(self.slot(i, r) in self.running for r in ROLES) and not self.enabled(i, self.load(i)))
            super().queue(i, *args, **kwargs)

    def current_generation(self, i):
        return self.generation if i == 1 else self.generations[i]

    @staticmethod
    def slot(i, role):
        return role if i == 1 else (i, role)

    def step(self, i):
        if i not in (1, 2, 3):
            return
        with self.lock[i]:
            state = self.load(i)
            if not self.enabled(i, state) or i in self.busy:
                return
            for role in ROLES:
                slot = self.slot(i, role)
                if (slot in self.running or role in state.get("monitor_holds", {})
                        or time.monotonic() < self.due.get(slot, 0)):
                    continue
                self.running.add(slot)
                try:
                    threading.Thread(target=self._poll, args=(role, self.current_generation(i), i),
                                     daemon=True, name="monitor-" + role).start()
                except Exception:
                    self.running.remove(slot)
                    raise

    def _poll(self, role, generation, i=1):
        slot = self.slot(i, role)
        try:
            with self.lock[i]:
                state = self.load(i)
                if generation != self.current_generation(i) or not self.enabled(i, state):
                    return
            old = state["quotes"].get(role, {})
            try:
                count = terminal_count(i, role)
                if count > 1:
                    q = dict(connected=False, diagnostic="DUPLICATE_TERMINAL")
                else:
                    # An existing terminal is never silently switched to another login.
                    if count:
                        state["accounts"][role].pop("password", None)
                    self.check(i, state, role)
                    q = state["quotes"][role]
                    q["session"] = bool(count)
                    if q.get("diagnostic") in ("MT5_INIT -10005", "WINE_TIMEOUT"):
                        try:
                            if (later(role) if i == 1 else later(role, i)):
                                q["diagnostic"] = "LIVEUPDATE_DEFERRED"
                        except Exception:
                            pass
            except Exception:
                q = dict(connected=False, diagnostic="MONITOR_ERROR")
            with self.lock[i]:
                latest = self.load(i)
                if generation != self.current_generation(i) or not self.enabled(i, latest):
                    return
                q["checked"] = self.clock()
                ok = q["connected"]
                if ok:
                    if not old.get("connected") or not q["session"]:
                        q["since"] = q["checked"]
                    q["samples"] = (old.get("samples", 0) if q["session"] else 0) + 1
                    self.blocked.discard((i, role))
                    delay = self.interval
                else:
                    q["failures"] = old.get("failures", 0) + 1
                    delay = min(120, self.interval * 2 ** min(3, q["failures"] - 1))
                    if q.get("diagnostic") in self.hard_errors or (
                        q.get("diagnostic") in ("MT5_INIT -10005", "WINE_TIMEOUT")
                        and q["failures"] >= 3
                    ):
                        latest.setdefault("monitor_holds", {})[role] = q["diagnostic"]
                    self.blocked.add((i, role))
                self.due[slot] = time.monotonic() + delay
                latest["quotes"][role] = q
                changed = old.get("connected") != ok or old.get("diagnostic") != q.get("diagnostic")
                event = role + (" connected" if ok else " disconnected")
                self.save(i, latest, event if changed else None)
        finally:
            with self.lock[i]:
                self.running.discard(slot)
