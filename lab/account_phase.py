"""First paired execution using identities selected from the account dashboard."""

import json
import math
from decimal import Decimal, ROUND_CEILING

from . import immediate, phase_policy
from .broker import Direct, probe_error
from .engine import Lab, OPPOSITE, ROLES, initial, require

PHASE = 1
ENTRY_STRATEGIES = {"immediate": "Immediate · اسپایک و فاصلهٔ قیمتی", "spike": "اسپایک · ورود پس از بسته‌شدن کندل"}
LOCKED = {"armed", "prop_pending", "personal_pending", "paired", "review", "day_limit"}


class AccountPhase(Direct):
    retry_feed = True

    def __init__(self, path, key, accounts, source=immediate.chart, **options):
        self.registry = accounts
        super().__init__(path, key, transport=accounts.terminals.trade, source=source, **options)
        with self.db_lock, self.db:
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS phase_runs (
                    id INTEGER PRIMARY KEY, finished INTEGER NOT NULL, status TEXT NOT NULL, report BLOB NOT NULL
                )
            """)

    def entry_chart(self, state, source=None):
        if source is None and state.get("entry_strategy") == "spike":
            return immediate.chart("spike")
        return super().entry_chart(state, source)

    def reserved(self):
        state = self.load(PHASE)
        if state["status"] not in LOCKED:
            return set()
        return {entry["id"] for entry in state["accounts"].values()}

    @staticmethod
    def tick_offsets(settings):
        offsets = {}
        for role in ROLES:
            offset = int(settings[role].get("tick_offset_minutes", 0))
            require(-840 <= offset <= 840 and offset % 15 == 0)
            offsets[role] = offset
        return offsets

    def preview(self, ids, settings, distance, manual=None):
        choices = self.registry.phase_accounts(ids)
        offsets = self.tick_offsets(settings)
        return {role: self.transport(PHASE, role, choices[role], "configuration", {
            "symbol": settings[role]["symbol"].strip(),
            "volume": settings[role]["volume"],
            "tick_offset_minutes": offsets[role],
            "stop_distance": distance if role == "prop" and manual is None else None,
            "bracket": manual if role == "prop" else None,
        }) for role in ROLES}

    def start_selected(self, ids, settings, distance, target, manual=None, strategy="immediate"):
        if manual is None and strategy not in ENTRY_STRATEGIES:
            raise ValueError("استراتژی ورود نامعتبر است")
        target = float(target)
        require(math.isfinite(target) and target > 0)
        if manual is None:
            distance = float(distance)
            require(math.isfinite(distance) and distance > 0)
        else:
            manual = dict(side=manual["side"], stop=float(manual["stop"]), take=float(manual["take"]),
                          unit=manual.get("unit", "price"))
            require(manual["side"] in ("BUY", "SELL") and manual["unit"] in ("price", "cash")
                    and all(math.isfinite(value) and value > 0 for value in (manual["stop"], manual["take"])))
        settings = {role: dict(settings[role]) for role in ROLES}
        offsets = self.tick_offsets(settings)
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
                                         "stop_distance": distance if role == "prop" and manual is None else None,
                                         "bracket": manual if role == "prop" else None})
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
            estimate = prop["stop_cash"]
            if manual is not None and manual["unit"] == "cash":
                estimate = max(estimate, manual["stop"])
            nominal = float(Decimal(str(estimate)).quantize(Decimal("0.01"), rounding=ROUND_CEILING))
            if not 0 < nominal <= budget:
                raise ValueError("حد ضرر برآوردی از سقف ریسک معامله بیشتر است")
            confirmed_target = round(quote["balance"] * (1 + target / 100), 2)
            require(math.isfinite(confirmed_target) and confirmed_target > quote["balance"])
            settings["prop"]["sl"] = nominal
            state.update(target_percent=target, session=session, configuration_pending=True, tick_offsets=offsets)
            state.pop("manual_entry", None)
            state.pop("stop_distance", None)
            if manual is None:
                state["entry_strategy"] = strategy
                state["stop_distance"] = distance
            else:
                state.pop("entry_strategy", None)
                tp_cash = float(prop["take_cash"])
                require(math.isfinite(tp_cash) and tp_cash > 0)
                state["manual_entry"] = dict(manual, take_cash=tp_cash)
            self.save(PHASE, state, "accounts selected and verified")
            current = phase_policy.trading_session(self.clock())
            require(current["active"] and current["day"] == session["day"])
            if manual is None:
                self.start(PHASE, settings, session["day"])
            else:
                Lab.start(self, PHASE, settings, session["day"])
            state = self.load(PHASE)
            state["target"] = round(state["base"] * (1 + target / 100), 2)
            state.pop("configuration_pending")
            self.save(PHASE, state, "session and parameters confirmed")

    def intent(self, i, state, role, side):
        intent = super().intent(i, state, role, side)
        if "tick_offsets" in state:
            intent["tick_offset_minutes"] = state["tick_offsets"][role]
        manual = state.get("manual_entry")
        if manual is not None:
            if role == "prop":
                intent.update(bracket=manual, tp=manual["take_cash"])
            else:
                settings = state["settings"]
                expected = round(manual["take_cash"] * settings["personal"]["volume"] / settings["prop"]["volume"], 2)
                intent.update(expected_loss=expected, guard_loss=expected + phase_policy.PERSONAL_GUARD_MARGIN)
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
                if state.get("configuration_pending"):
                    self.halt(i, state, "configuration confirmation incomplete")
                    return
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
                    acknowledged = record.get("open", {})
                    if receipt:
                        evidence[role] = self.transport(PHASE, role, account, "status", receipt)
                    elif acknowledged.get("order_id") and acknowledged.get("deal"):
                        intent = dict(record["intent"], **acknowledged)
                        evidence[role] = self.transport(PHASE, role, account, "recover_acknowledged", intent)
                    else:
                        evidence[role] = self.transport(PHASE, role, account, "exposure", {})
                except Exception as exc:
                    evidence[role] = {"state": probe_error(exc)}
            state["recovery"] = evidence
            self.save(PHASE, state, "broker evidence refreshed without submitting orders")

    def inspect_preflight(self, offsets=None):
        """Recheck the stopped direct run without placing an order."""
        with self.lock[PHASE]:
            state = self.load(PHASE)
            require(state["status"] == "review" and state.get("manual_entry") is not None
                    and not state["pair"] and state["count"] == 0)
            side = state["manual_entry"]["side"]
            state["preflight"] = {}
            for role in ROLES:
                try:
                    if not self.check(PHASE, state, role):
                        result = dict(state="blocked", diagnostic="CONNECTION_UNVERIFIED")
                    else:
                        intent = self.intent(PHASE, state, role, side if role == "prop" else OPPOSITE[side])
                        if offsets is not None:
                            intent["tick_offset_minutes"] = offsets[role]
                        result = self.request(PHASE, state, role, "check", dict(intent, measure_margin=True))
                except Exception as exc:
                    result = dict(state="blocked", diagnostic=probe_error(exc))
                state["preflight"][role] = result
            self.save(PHASE, state, "order checks repeated without submitting orders")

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
