"""Connection-only commissioning of Direct. The worker only receives 'probe'."""
import os
import secrets
import threading
from pathlib import Path

from .app import main
from .engine import require, ROLES
from .broker import Direct, call, ProbeFailure


def observe(i, role, credentials, op, params):
    if op != "snapshot" or params:
        raise ValueError("connection test only")
    result = call(i, role, credentials, "probe", {})
    failure = result.get("failure")
    if failure == "INIT":
        code = result.get("code")
        if type(code) is int and -100000 <= code <= 0:
            raise ProbeFailure(f"MT5_INIT {code}")
    if failure in ("TERMINAL_MISSING", "TERMINAL_OFFLINE", "NO_ACCOUNT", "IDENTITY_MISMATCH"):
        raise ProbeFailure(failure)
    return result


def terminal_count(i, role):
    path = os.getenv(f"MT5_{i}_{role.upper()}", "").lower().encode()
    if not path:
        return 0
    count = 0
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid != os.getuid():
                continue
            command = (proc / "cmdline").read_bytes().split(b"\0", 1)[0]
            count += int(command.strip(b'"').lower() == path)
        except OSError:
            continue
    return count


class Probe(Direct):
    probe = True

    def __init__(self, path, key):
        super().__init__(path, key, transport=observe)

        self.busy = {}
        self.tokens = {i: secrets.token_hex(16) for i in self.lock}
        self.blocked = set()

    def public(self, i):
        with self.lock[i]:
            data = super().public(i)
            data.update(testing=self.busy.get(i), ticket=self.tokens[i])
            return data

    def register(self, i, *args, **kwargs):
        with self.lock[i]:
            require(i not in self.busy)
            super().register(i, *args, **kwargs)
            self.tokens[i] = secrets.token_hex(16)

    def queue(self, i, role, ticket, session=False):
        with self.lock[i]:
            state = self.load(i)
            require(role in ROLES and role in state["accounts"] and state["status"] == "setup")
            if i in self.busy or ticket != self.tokens[i]:
                return
            self.tokens[i] = secrets.token_hex(16)
            count = terminal_count(i, role)
            if count > 1 or (count and (i, role) in self.blocked and not session):
                state["quotes"][role] = dict(connected=False, checked=self.clock(),
                                              diagnostic="TERMINAL_STILL_RUNNING")
                self.save(i, state, role + " retry blocked")
                return
            if session and count != 1:
                state["quotes"][role] = dict(connected=False, checked=self.clock(),
                                              diagnostic="NO_RUNNING_TERMINAL")
                self.save(i, state, role + " terminal not running")
                return
            self.busy[i] = role
            try:
                threading.Thread(target=self._finish, args=(i, role, state, session), daemon=True).start()
            except Exception:
                self.busy.pop(i, None)
                raise

    def _finish(self, i, role, state, session):
        try:
            if session:
                # The worker must not receive the stored password for a session read.
                c = state["accounts"][role]
                view = dict(state, accounts={role: dict(login=c["login"], server=c["server"])})
                ok = self.check(i, view, role)
                state["quotes"][role]["session"] = True
            else:
                ok = self.check(i, state, role)
            with self.lock[i]:
                if ok:
                    self.blocked.discard((i, role))
                else:
                    self.blocked.add((i, role))
                label = " session" if session else ""
                self.save(i, state, role + label + (" connected" if ok else " disconnected"))
        finally:
            with self.lock[i]:
                self.busy.pop(i, None)

    def start(self, *args, **kwargs):
        raise ValueError("connection test only")

    def step(self, *args, **kwargs):
        return


if __name__ == "__main__":
    if os.getenv("TWOSIDES_MONITOR") == "1":
        if os.getenv("TWOSIDES_DEMO_TEST") == "1":
            from .manual import Manual
            main(Manual, "direct.sqlite")
            raise SystemExit
        from .monitor import Monitor
        main(Monitor, "direct.sqlite")
    else:
        main(Probe, "direct.sqlite")
