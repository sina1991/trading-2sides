"""Three independent demo phase chains using the existing Direct state machine."""
import hashlib
import json
import os
from pathlib import Path
from .app import main
from .broker import Direct, run_snapshot
from .engine import ROLES, require
from .probe import observe, terminal_count


def transport(i, role, credentials, op, payload):
    require(i in (1, 2, 3) and role in ROLES)
    require(credentials["server"] == "MetaQuotes-Demo")
    if i == 1:
        require(hashlib.sha256(credentials["login"].encode()).hexdigest()
                == os.environ["DEMO_" + role.upper() + "_SHA"])
    count = terminal_count(i, role)
    require(count <= 1)
    if op == "snapshot":
        c = dict(credentials)
        if count:
            c.pop("password", None)
        return observe(i, role, c, "snapshot", {})
    require(count == 1)
    terminal = os.environ[f"MT5_{i}_{role.upper()}"]
    paths = [os.environ.get(f"MT5_{phase}_{r.upper()}", "").casefold()
             for phase in (1, 2, 3) for r in ROLES]
    require(paths.count(terminal.casefold()) == 1)
    cmd = json.loads(os.environ["MT5_READER_CMD"])
    require(cmd[-1] == "reader.py")
    identity = dict(login=credentials["login"], server=credentials["server"],
                    role=role, manual_demo=True, chain_demo=True)
    source = Path(__file__).with_name("mt5_worker.py").read_text(encoding="utf-8")
    return run_snapshot(cmd[:-1] + ["-c", source], [terminal, identity, op, payload], timeout=20)


class Chain(Direct):
    chain = True

    def __init__(self, path, key, **kwargs):
        super().__init__(path, key, transport=kwargs.pop("transport", transport), **kwargs)

    def step(self, i, source=None):
        with self.lock[i]:
            s = self.load(i)
            if s["status"] == "setup":
                if s.get("monitoring") and all(r in s["accounts"] for r in ROLES):
                    if any(self.clock()-s["quotes"].get(r, {}).get("checked", 0) >= 15 for r in ROLES):
                        for r in ROLES:
                            self.check(i, s, r)
                        self.save(i, s)
                return
        return super().step(i, source)

    def start(self, i, settings, day):
        # The manual journal survives switching runtimes. Never ignore an open trial.
        trial = self.load(1).get("trial", {})
        require(trial.get("state") not in ("requested", "sending", "paired", "closing", "review"))
        require(settings["prop"]["symbol"].strip() == "XAUUSD"
                and settings["personal"]["symbol"].strip() == "XAUUSD")
        # Enforce the phase's documented per-trade risk ceiling as well as Direct's daily checks.
        with self.lock[i]:
            s = self.load(i)
            require(self.refresh(i, s))
            require(0 < float(settings["prop"]["sl"]) <= s["quotes"]["prop"]["balance"] * .02)
            super().start(i, settings, day)


if __name__ == "__main__":
    main(Chain, "direct.sqlite")
