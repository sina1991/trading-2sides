"""Opt-in demo runtime. PersonalEA is the sole personal order writer."""
import os

from .app import main
from .chain import Chain
from .ea_sync import Mailbox
from .engine import require


class EAChain(Chain):
    ea_runtime = True

    def __init__(self, path, key, *, mailbox=None, **kwargs):
        self.box = mailbox or Mailbox(os.environ["TWOSIDES_EA_DIR"])
        super().__init__(path, key, **kwargs)

    def public(self, i):
        with self.lock[i]:
            view = super().public(i)
            view["ea_health"] = self.box.health(i, self.load(i)["accounts"])
            view["ea_exit"] = self.box.exit_metrics(i, view.get("last"))
            return view

    def start(self, i, settings, day):
        with self.lock[i]:
            self.box.ready(i, self.load(i)["accounts"])
            return super().start(i, settings, day)

    def check_margin(self, i, start=False):
        with self.lock[i]:
            if not super().check_margin(i, start=start):
                return False
            state = self.load(i)
            health = self.box.health(i, state["accounts"])
            if all(health.values()):
                return True
            report = state["margin_report"]
            report["ok"] = False
            for role, ready in health.items():
                if not ready:
                    report["rows"].append(dict(role=role, side="—", state="blocked",
                                               stage="EA", diagnostic="EA_OFFLINE"))
            self.save(i, state, "EA readiness blocked")
            return False

    def request(self, i, s, r, op, p):
        if op == "open":
            s["stage"] = "EA readiness"
            self.box.ready(i, s["accounts"])
            if r == "personal":
                s["stage"] = "EA personal open"
                return self.box.follow(i, s["accounts"], s["pair"]["prop"]["receipt"],
                                       p, self.cancel[i].is_set)
        require(op != "close")
        return super().request(i, s, r, op, p)

    def intent(self, i, s, r, side):
        p = super().intent(i, s, r, side)
        if r == "personal":
            p["ea_owned"] = True
        return p

    def order(self, i, s, r, op, p):
        if op == "close":
            # Never race an EA by resubmitting close. Re-read once for a stale snapshot.
            s["stage"] = "EA exit pending or failed"
            require(r == "personal" and p.get("ea_owned"))
            return self.request(i, s, r, "status", p)
        return super().order(i, s, r, op, p)

    def monitor(self, i, s):
        require(s["pair"]["personal"]["receipt"].get("ea_owned"))
        super().monitor(i, s)


if __name__ == "__main__":
    main(EAChain, "direct.sqlite")
