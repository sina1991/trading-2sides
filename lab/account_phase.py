"""First paired execution using identities selected from the account dashboard."""

import json
import math
from decimal import Decimal, ROUND_CEILING

from . import immediate, phase_policy
from .broker import Direct, probe_error
from .engine import ROLES, initial, require

PHASE = 1
LOCKED = {"armed", "prop_pending", "personal_pending", "paired", "review", "day_limit"}


class AccountPhase(Direct):
    def __init__(self, path, key, accounts, source=immediate.chart, **options):
        self.registry = accounts
        super().__init__(path, key, transport=accounts.terminals.trade, source=source, **options)
        with self.db_lock, self.db:
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS phase_runs (
                    id INTEGER PRIMARY KEY, finished INTEGER NOT NULL, status TEXT NOT NULL, report BLOB NOT NULL
                )
            """)

    def reserved(self):
        state = self.load(PHASE)
        if state["status"] not in LOCKED:
            return set()
        return {entry["id"] for entry in state["accounts"].values()}

    def preview(self, ids, settings, distance):
        choices = self.registry.phase_accounts(ids)
        return {role: self.transport(PHASE, role, choices[role], "configuration", {
            "symbol": settings[role]["symbol"].strip(),
            "volume": settings[role]["volume"],
            "stop_distance": distance if role == "prop" else None,
        }) for role in ROLES}

    def start_selected(self, ids, settings, distance, target):
        distance, target = float(distance), float(target)
        require(all(math.isfinite(value) and value > 0 for value in (distance, target)))
        settings = {role: dict(settings[role]) for role in ROLES}
        with self.lock[PHASE]:
            state = self.load(PHASE)
            require(state["status"] == "setup" and ids[0] != ids[1])
            session = phase_policy.trading_session(self.clock())
            if not session["active"]:
                raise ValueError("خارج از پنجرهٔ ورود اروپا تا آمریکا")
            state["accounts"] = self.registry.phase_accounts(ids)
            state["quotes"] = {}
            reports = {}
            for role in ROLES:
                account = state["accounts"][role]
                report = self.transport(PHASE, role, account, "ready",
                                        {"symbol": settings[role]["symbol"], "contract_report": True,
                                         "volume": settings[role]["volume"],
                                         "stop_distance": distance if role == "prop" else None})
                require(report["state"] == "ready")
                reports[role] = report
                require(self.check(PHASE, state, role))
            prop, personal = reports["prop"], reports["personal"]
            require(prop["currency"] == personal["currency"]
                    and prop["contract_size"] == personal["contract_size"]
                    and all(report["base_asset"] == "XAU" and report["quote_asset"] == "USD"
                            for report in reports.values()))
            quote = state["quotes"]["prop"]
            budget = phase_policy.TRADE_RISK_PERCENT / 100 * min(quote["balance"], quote["equity"])
            nominal = float(Decimal(str(prop["stop_cash"])).quantize(Decimal("0.01"), rounding=ROUND_CEILING))
            if not 0 < nominal <= budget:
                raise ValueError("حد ضرر برآوردی از سقف ریسک معامله بیشتر است")
            confirmed_target = round(quote["balance"] * (1 + target / 100), 2)
            require(math.isfinite(confirmed_target) and confirmed_target > quote["balance"])
            settings["prop"]["sl"] = nominal
            self.save(PHASE, state, "accounts selected and verified")
            current = phase_policy.trading_session(self.clock())
            require(current["active"] and current["day"] == session["day"])
            self.start(PHASE, settings, session["day"])
            state = self.load(PHASE)
            state.update(target=round(state["base"] * (1 + target / 100), 2),
                         target_percent=target, stop_distance=distance, session=session)
            self.save(PHASE, state, "session and parameters confirmed")

    def intent(self, i, state, role, side):
        intent = super().intent(i, state, role, side)
        if role == "prop":
            quote = state["quotes"][role]
            require(intent["sl"] <= phase_policy.TRADE_RISK_PERCENT / 100 * min(
                state["base"], quote["balance"], quote["equity"]))
            if "stop_distance" in state:
                intent["stop_distance"] = state["stop_distance"]
        return intent

    def order(self, i, state, role, operation, payload):
        if role == "prop" and operation == "open":
            session = phase_policy.trading_session(self.clock())
            require(session["active"] and session["day"] == state["day"])
        return super().order(i, state, role, operation, payload)

    def step(self, i=PHASE, source=None):
        with self.lock[i]:
            state = self.load(i)
            if state["status"] == "armed":
                session = phase_policy.trading_session(self.clock())
                if state["count"] >= 1:
                    self.save(i, dict(state, status="ended"), "first pair completed")
                    return
                if not session["active"] or session["day"] != state["day"]:
                    self.save(i, dict(state, status="ended"), "entry session closed")
                    return
            super().step(i, source)
            state = self.load(i)
            if state["status"] == "armed" and state["count"] >= 1:
                self.save(i, dict(state, status="ended"), "first pair completed")

    def inspect(self):
        """Refresh broker evidence after interruption without resubmitting an order."""
        with self.lock[PHASE]:
            state = self.load(PHASE)
            require(state["status"] == "review")
            evidence = {}
            for role in ROLES:
                account = state["accounts"].get(role)
                if account is None:
                    continue
                try:
                    record = state["pair"].get(role, {})
                    receipt = record.get("receipt")
                    if receipt is None and record.get("open", {}).get("position"):
                        receipt = dict(record["intent"], **record["open"])
                    if receipt:
                        evidence[role] = self.transport(PHASE, role, account, "status", receipt)
                    else:
                        evidence[role] = self.transport(PHASE, role, account, "exposure", {})
                except Exception as exc:
                    evidence[role] = {"state": probe_error(exc)}
            state["recovery"] = evidence
            self.save(PHASE, state, "broker evidence refreshed without submitting orders")

    def archive(self):
        with self.lock[PHASE]:
            state = self.load(PHASE)
            require(state["status"] in {"review", "ended", "passed", "exhausted", "day_limit"})
            for role, account in state["accounts"].items():
                exposure = self.transport(PHASE, role, account, "exposure", {})
                require(exposure["state"] == "exposure" and exposure["positions"] == exposure["orders"] == 0)
            report = self.vault.encrypt(json.dumps(self.public(PHASE), allow_nan=False).encode())
            empty = self.vault.encrypt(json.dumps(initial()).encode())
            with self.db_lock, self.db:
                self.db.execute("INSERT INTO phase_runs(finished, status, report) VALUES (?, ?, ?)",
                                (int(self.clock()), state["status"], report))
                self.db.execute("UPDATE phases SET payload=? WHERE id=?", (empty, PHASE))
            self.cancel[PHASE].clear()

    def reports(self):
        with self.db_lock:
            return self.db.execute("SELECT id, status FROM phase_runs ORDER BY id DESC").fetchall()

    def report(self, run_id):
        with self.db_lock:
            row = self.db.execute("SELECT report FROM phase_runs WHERE id=?", (run_id,)).fetchone()
        return json.loads(self.vault.decrypt(row[0])) if row else None
