"""Three independent demo phase chains using the existing Direct state machine."""
import hashlib
import json
import os
from pathlib import Path
from .app import main
from .broker import Direct, run_snapshot, probe_error, ProbeFailure
from .monitor import later
from .engine import ROLES, require, initial
from . import phase_policy
from .probe import observe, terminal_count


def transport(i, role, credentials, op, payload):
    require(i in (1, 2, 3) and role in ROLES)
    if credentials["server"] != "MetaQuotes-Demo":
        raise ProbeFailure("DEMO_SERVER_REQUIRED")
    if i == 1:
        if hashlib.sha256(credentials["login"].encode()).hexdigest() != os.environ["DEMO_" + role.upper() + "_SHA"]:
            raise ProbeFailure("DEMO_PIN_MISMATCH")
    count = terminal_count(i, role)
    if count > 1:
        raise ProbeFailure("DUPLICATE_TERMINAL")
    terminal = os.environ[f"MT5_{i}_{role.upper()}"]
    paths = [os.environ.get(f"MT5_{phase}_{r.upper()}", "").casefold()
             for phase in (1, 2, 3) for r in ROLES]
    require(paths.count(terminal.casefold()) == 1)
    if op == "snapshot":
        c = dict(credentials)
        if count:
            c.pop("password", None)
        return observe(i, role, c, "snapshot", {})
    if count != 1:
        raise ProbeFailure("TERMINAL_MISSING")
    cmd = json.loads(os.environ["MT5_READER_CMD"])
    require(cmd[-1] == "reader.py")
    identity = dict(login=credentials["login"], server=credentials["server"],
                    role=role, manual_demo=True, chain_demo=True)
    source = Path(__file__).with_name("mt5_worker.py").read_text(encoding="utf-8")
    return run_snapshot(cmd[:-1] + ["-c", source], [terminal, identity, op, payload], timeout=20)


class Chain(Direct):
    clean_dashboard = True
    chain = True

    def __init__(self, path, key, **kwargs):
        self.review_due = {}  # Lab.__init__ may call halt during restart.
        prepare = kwargs.pop("prepare_terminal", None)
        super().__init__(path, key, transport=kwargs.pop("transport", transport), **kwargs)
        self.preparation_due = {}
        self.prepare_terminal = prepare

    def register(self, i, role, login, server, password):
        with self.lock[i]:
            require(role in ROLES and server == "MetaQuotes-Demo")
            s = self.load(i)
            require(s["status"] == "setup" and not self.running_trial())
            require(login.isascii() and login.isdecimal() and str(int(login)) == login
                    and 0 < int(login) < 2**63 and 0 < len(password) <= 512)
            require(all(r == role or x["login"] != login for r,x in s["accounts"].items()))
            if self.transport is transport:
                for other in (1,2,3):
                    if other == i:
                        continue
                    phase = self.load(other)
                    if phase["status"] not in ("setup","ended","passed","exhausted"):
                        require(all(account["login"] != login for account in phase["accounts"].values()))
                pin = os.getenv("DEMO_" + role.upper() + "_SHA")
                try:
                    if i == 1 and hashlib.sha256(login.encode()).hexdigest() != pin:
                        raise ProbeFailure("DEMO_PIN_MISMATCH")
                    self.bind(i, role, s, dict(login=login, server=server, password=password))
                except Exception as exc:
                    s.pop("margin_report", None)
                    s["quotes"].pop(role, None)
                    s["binding_error"] = dict(role=role, code=probe_error(exc))
                    self.save(i, s, "demo binding not verified")
                    return
            super().register(i, role, login, server, password)
            self.preparation_due[i] = 0
            s = self.load(i)
            if s.get("binding_error",{}).get("role") == role:
                s.pop("binding_error",None)
            s.pop("margin_report",None)
            self.save(i,s)

    def registered_accounts(self):
        """List demo account identities currently registered in the phase slots."""
        return sorted({account["login"] for phase in (1, 2, 3)
                       for account in self.load(phase)["accounts"].values()})

    def select_account(self, i, role, login):
        for phase in (i, *(j for j in (1, 2, 3) if j != i)):
            for account in self.load(phase)["accounts"].values():
                if account["login"] == login:
                    if i == 1 and self.transport is transport:
                        pin = os.getenv("DEMO_" + role.upper() + "_SHA")
                        require(hashlib.sha256(login.encode()).hexdigest() == pin)
                    self.register(i, role, login, account["server"], account["password"])
                    return
        raise ValueError("account is not registered")

    def test_account_connection(self, i, role):
        with self.lock[i]:
            s = self.load(i)
            require(role in ROLES and role in s["accounts"])
            self.check(i, s, role)
            self.save(i, s)

    def bind(self, i, role, s, credentials):
        old = s["accounts"].get(role, credentials)
        terminal = os.environ[f"MT5_{i}_{role.upper()}"]
        expected = ("C:\\" + ("" if i==1 else f"Phase{i}") + role.capitalize()
                    + "\\terminal64.exe")
        paths = [os.getenv(f"MT5_{j}_{r.upper()}", "").casefold()
                 for j in (1,2,3) for r in ROLES]
        require(terminal == expected and paths.count(expected.casefold()) == 1)
        n = terminal_count(i,role)
        require(n <= 1)
        cmd = json.loads(os.environ["MT5_READER_CMD"])
        require(cmd[-1] == "reader.py")
        worker = Path(__file__).with_name("bind_demo.py").read_text(encoding="utf-8")
        old_hash = hashlib.sha256(old["login"].encode()).hexdigest()
        result = run_snapshot(cmd[:-1]+["-c",worker], [terminal,old_hash,credentials,n==1], timeout=85)
        if result != "OK":
            raise ProbeFailure(result if result in ("NOT_USD_DEMO","WRONG_IDENTITY",
                "EXPOSURE_OR_UNKNOWN","OFFLINE","WRONG_PATH") else "DEMO_LOGIN_FAILED")

    def running_trial(self):
        return self.load(1).get("trial", {}).get("state") in (
            "requested", "sending", "paired", "closing", "review")

    def request(self, i, s, r, op, p):
        result = super().request(i,s,r,op,p)
        if op == "check":
            s.setdefault("preflights", {})[r] = {k:result[k] for k in ("state","stage","retcode") if k in result}
            self.save(i,s,r+" preflight "+result["state"])
        return result

    def unresolved_debit(self, s):
        """Return the observed debit eligible for explicit operator accounting."""
        pair = s.get("pair", {})
        prop = pair.get("prop", {})
        ack = prop.get("open", {})
        if (s["status"] != "review" or s.get("recovery_error") != "ORDER_HISTORY_MISSING"
                or s.get("inspection", {}).get("empty") is not True
                or set(pair) != {"prop"} or "close" in prop
                or prop.get("result") != "unconfirmed" or ack.get("code") != 10009
                or not 1 <= s["count"] <= 5 or s["count"] != len(s.get("closed", [])) + 1):
            return None
        intent = prop["intent"]
        if (not ack.get("order_id") or ack.get("volume") != intent["volume"]
                or abs(intent["balance"] - s["base"] - s["pnl"]) >= .005):
            return None
        q = s["quotes"]
        if not all(q.get(role, {}).get("connected") for role in ROLES):
            return None
        if abs(q["personal"]["balance"] - s["personal_base"] - s["personal_pnl"]) >= .005:
            return None
        debit = round(intent["balance"] - q["prop"]["balance"], 2)
        return debit if 0 < debit < float("inf") else None

    def record_unresolved_debit(self, s):
        debit = self.unresolved_debit(s)
        if debit is None or abs(debit - s["pair"]["prop"]["intent"]["sl"]) >= .005:
            return False
        pair = s["pair"]
        pair["prop"].update(net=-debit, result="balance_adjustment")
        pair.update(personal=dict(net=0, result="not_sent"), day=s["day"],
                    incomplete=True, operator_adjustment=True)
        s.setdefault("closed", []).append(pair)
        s.update(pair={}, pnl=round(s["quotes"]["prop"]["balance"] - s["base"], 2),
                 day_pnl=round(s["day_pnl"] - debit, 2), losses=s["losses"] + 1,
                 reason="balance debit matches planned SL; exit history unavailable",
                 resume_reconciled=True)
        s.pop("recovery_error", None)
        return True

    def reconcile(self, i, release=False):
        with self.lock[i]:
            s = self.load(i)
            require(s["status"] == "review")
            rows = {}
            for r in ROLES:
                try:
                    c = s["accounts"][r]
                    # Reuse the credential-aware snapshot only for a missing slot.
                    q = self.transport(i, r, c, "snapshot", {})
                    require(q["connected"] is True and str(q["login"]) == c["login"]
                            and q["server"] == c["server"] and q["currency"] == "USD")
                    row = self.transport(i,r,c,"inspect",{})
                    require(row["state"] == "observed" and type(row["pending"]) is int
                            and row["pending"] >= 0 and isinstance(row["positions"],list))
                    rows[r] = row
                    s["quotes"][r] = dict(connected=True, checked=self.clock(), since=self.clock(),
                                          balance=q["balance"], equity=q["equity"], currency="USD")
                except Exception as exc:
                    code = probe_error(exc)
                    if code in ("MT5_INIT -10005","WINE_TIMEOUT") and self.transport is transport:
                        try:
                            if later(r,i):
                                code = "LIVEUPDATE_DEFERRED"
                        except Exception:
                            pass
                    rows[r] = dict(state="unknown", diagnostic=code)
                    s["quotes"][r] = dict(connected=False,checked=self.clock(),diagnostic=code)
            empty = all(x.get("state")=="observed" and x.get("positions")==[] and x.get("pending")==0
                        for x in rows.values())
            pair = s.get("pair", {})
            prop = pair.get("prop", {})
            ack = prop.get("open", {})
            if (empty and prop.get("result") == "unconfirmed" and "personal" not in pair
                    and "close" not in prop):
                try:
                    require(s["count"] == len(s.get("closed", [])) + 1 and 1 <= s["count"] <= 5)
                    require(abs(prop["intent"]["balance"] - s["base"] - s["pnl"]) < .005)
                    require(ack.get("code") == 10009 and ack.get("volume") == prop["intent"]["volume"])
                    p = dict(prop["intent"], **{k:ack[k] for k in ("order_id","deal")})
                    result = self.transport(i,"prop",s["accounts"]["prop"],"recover",p)
                    s["history_probe"] = result.get("history_probe", {})
                    if result.get("diagnostic") == "ORDER_HISTORY_MISSING":
                        raise ProbeFailure("ORDER_HISTORY_MISSING")
                    require(result["state"] == "closed" and result["reason"] in ("sl","tp"))
                    require(abs(s["quotes"]["prop"]["balance"]-p["balance"]-result["net"]) < .005)
                    require(abs(s["quotes"]["personal"]["balance"]-s["personal_base"]-s["personal_pnl"]) < .005)
                    require((result["reason"] == "sl" and result["net"] < 0)
                            or (result["reason"] == "tp" and result["net"] > 0))
                    s.pop("recovery_error", None)
                    prop.update(net=result["net"], result="closed", recovery=result)
                    pair.update(personal=dict(net=0, result="not_sent"), day=s["day"], incomplete=True)
                    s.setdefault("closed",[]).append(pair)
                    s.update(pair={}, pnl=round(s["quotes"]["prop"]["balance"]-s["base"],2),
                             day_pnl=round(s["day_pnl"]+result["net"],2),
                             losses=s["losses"]+int(result["net"]<0),
                             reason="prop close verified; personal was not submitted", resume_reconciled=True)
                    self.save(i,s,"unpaired prop close reconciled")
                except Exception as exc:
                    s["recovery_error"] = probe_error(exc)
            previous = s.get("inspection",{}).get("empty") is True
            if (not s.get("pair") and not s.get("closed") and s.get("stage") in
                    ("prop check","personal check") and s["count"] == 1):
                s["count"] = 0
            s["inspection"] = dict(accounts=rows,empty=empty,checked=self.clock())
            if self.record_unresolved_debit(s):
                self.save(i, s, "matched debit recorded without exit history")
            if release and previous and empty and not s.get("resume_reconciled") and not s.get("resume_restart"):
                if not s.get("pair") and not s.get("closed"):
                    s.update(status="setup",reason="",count=0,last=0)
                    s.pop("preflights",None)
                    self.preparation_due.pop(i,None)
                else:
                    # An interrupted chain with attempted orders needs accounting review.
                    # Never silently restart or discard confirmed fills.
                    s["reason"] = "accounts empty; chain accounting requires review"
            self.review_due[i] = self.clock() + (30 if empty else 60)
            self.save(i,s,"broker inspection "+s["status"] if release or previous != empty else None)

    def reset_phase(self, i, *, start=False):
        """Archive a stopped demo chain after checking both broker accounts."""
        with self.lock[i]:
            require(not self.running_trial())
            status = self.load(i)["status"]
            require(status in ("armed", "day_limit", "review", "ended", "passed", "exhausted"))
            if status in ("armed", "day_limit"):
                self.stop(i)
            elif status != "review":
                self.halt(i, self.load(i), "operator reset requested")
            self.reconcile(i)
            old = self.load(i)
            require(old["status"] == "review" and old.get("inspection", {}).get("empty") is True)
            archived = {key: value for key, value in old.items()
                        if key not in ("accounts", "archives", "trial", "trial_history")}
            archived["archived_at"] = self.clock()
            fresh = initial()
            fresh.update(accounts=old["accounts"], archives=old.get("archives", []) + [archived])
            for key in ("trial", "trial_history"):
                if key in old:
                    fresh[key] = old[key]
            self.cancel[i].clear()
            self.save(i, fresh, "stopped chain archived after both demo accounts verified flat")
            self.preparation_due[i] = 0
            if start:
                self.start_auto(i)

    def start_fresh_after_review(self, i):
        self.reset_phase(i, start=True)

    def resume_reconciled(self, i):
        with self.lock[i]:
            self.reconcile(i)
            s = self.load(i)
            require(s["status"] == "review" and not s.get("pair")
                    and s.get("inspection",{}).get("empty") is True
                    and s.get("closed") and len(s["closed"]) == s["count"]
                    and ((s.get("resume_reconciled") and s["closed"][-1].get("incomplete"))
                         or s.get("resume_restart") is True))
            require(abs(s["quotes"]["prop"]["balance"]-s["base"]-s["pnl"]) < .005
                    and abs(s["quotes"]["personal"]["balance"]-s["personal_base"]-s["personal_pnl"]) < .005)
            if s["closed"][-1]["prop"]["net"] > 0:
                require(s["quotes"]["prop"]["balance"] >= s["target"])
            if s["quotes"]["prop"]["balance"] >= s["target"]:
                state = "passed"
            elif s["count"] >= 5 or s["pnl"] <= -s["base"]*.10 or s["day_pnl"] <= -s["base"]*.05:
                state = "ended"
            elif s["quotes"]["personal"]["balance"] <= 0:
                state = "exhausted"
            else:
                state = "day_limit" if s["losses"] >= 2 else "armed"
            self.cancel[i].clear()
            s.update(status=state,reason="",armed_at=self.clock(),exit_only=False)
            s.pop("inspection",None)
            s["market_checked"] = 0
            s.pop("recovery_error",None)
            s.pop("resume_reconciled",None)
            s.pop("resume_restart",None)
            self.save(i,s,"reconciled chain resumed")

    def halt(self, i, s, reason):
        s.pop("inspection",None)
        self.review_due.pop(i,None)
        if (reason in ("restart", "exit confirmed after interruption")
                and s["status"] in ("armed", "day_limit") and not s.get("pair")
                and s.get("closed") and len(s["closed"]) == s["count"]):
            s["resume_restart"] = True
        if (reason == "restart" and s["status"] == "paired"
                and all(s["pair"].get(r, {}).get("receipt") and
                        "close" not in s["pair"][r] for r in ROLES)):
            s.update(exit_only=True, reason="restart: exit monitoring only")
            self.save(i, s, s["reason"])
            return
        super().halt(i,s,reason)

    def market(self, i, s):
        specs = [self.transport(i,r,s["accounts"][r],"spec",dict(symbol="XAUUSD")) for r in ROLES]
        require(all(x["state"] == "spec" for x in specs) and specs[0]["day"] == specs[1]["day"])
        return specs[0]

    def check_margin(self, i, start=False):
        with self.lock[i]:
            s = self.load(i)
            require(s["status"] in (("setup",) if start else ("setup","review")))
            require(not s.get("binding_error") and not self.running_trial())
            require(all(r in s["accounts"] for r in ROLES))
            rows = []
            specs = {}
            loss = None
            prop_volume = None
            for role in ROLES:
                stage = "SESSION"
                try:
                    c = s["accounts"][role]
                    q = self.transport(i,role,c,"snapshot",{})
                    require(q["connected"] and str(q["login"]) == c["login"]
                            and q["server"] == c["server"] and q["currency"] == "USD")
                    s["quotes"][role] = dict(connected=True, checked=self.clock(), since=s["quotes"].get(role,{}).get("since",self.clock()),
                                              currency="USD",balance=q["balance"],equity=q["equity"])
                    if s["status"] == "setup" and (self.transport is transport or self.prepare_terminal):
                        stage = "PERMISSIONS"
                        from .demo_permissions import prepare_terminal
                        result = (self.prepare_terminal or prepare_terminal)(i, role, c)
                        if result.get("state") != "ready":
                            rows.append(dict(role=role, side="—", state="blocked", stage=stage,
                                             diagnostic=result.get("error", "PERMISSION_NOT_CONFIRMED")))
                            continue
                    stage = "SPEC"
                    spec = self.transport(i,role,c,"spec",dict(symbol="XAUUSD"))
                    require(spec["state"] == "spec")
                    specs[role] = spec["day"]
                    if role == "prop":
                        stage = "RISK_VOLUME"
                        cfg = phase_policy.risk_settings(i, spec, q["balance"])
                        loss = cfg["prop"]["sl"]
                        prop_volume = cfg["prop"]["volume"]
                    else:
                        cfg = phase_policy.settings(i, spec["loss"])
                    for side in ("BUY","SELL"):
                        stage = side
                        intent = dict(cfg[role], side=side, role=role, id="margin-check",
                                      measure_margin=True)
                        if role == "prop":
                            intent["tp"] = round(q["balance"] * phase_policy.TARGET_PERCENT[i]/100, 2)
                        result = self.transport(i,role,c,"check",intent)
                        rows.append(dict(role=role, side=side, volume=intent["volume"], **result))
                except Exception as exc:
                    code = probe_error(exc)
                    if stage == "SESSION":
                        s["quotes"][role] = dict(connected=False,checked=self.clock(),diagnostic=code)
                    rows.append(dict(role=role,side="—",state="unknown",stage=stage,diagnostic=code))
            if len(set(specs.values())) > 1:
                rows.append(dict(role="MT5",side="—",state="blocked",stage="DAY_MISMATCH"))
            ok = len(rows)==4 and all(x["state"]=="ready" for x in rows)
            previous = s.get("margin_report",{}).get("ok")
            s["margin_report"] = dict(checked=self.clock(), rows=rows, ok=ok, loss=loss, prop_volume=prop_volume)
            self.preparation_due[i] = self.clock()+90
            self.save(i,s,("margin check ready" if ok else "margin check blocked") if previous != ok else None)
            return ok

    def start_auto(self, i):
        with self.lock[i]:
            require(not self.load(i).get("binding_error") and not self.running_trial())
            if not self.check_margin(i, start=True):
                return
            spec = self.market(i, self.load(i))
            state = self.load(i)
            cfg = phase_policy.risk_settings(i, spec, state["quotes"]["prop"]["balance"])
            limit = round(state["quotes"]["prop"]["balance"] * .02, 2)
            if cfg["prop"]["sl"] > limit:
                state["reason"] = f"SL {cfg['prop']['sl']:.2f} USD > 2% risk limit {limit:.2f} USD"
                self.save(i, state, "fresh start blocked by per-trade risk limit")
                return
            self.start(i, cfg, spec["day"])
            s = self.load(i)
            s.pop("inspection",None)
            s["automatic_policy"] = True
            s["market_checked"] = self.clock()
            self.save(i, s, "simulator policy applied; broker day automatic")

    def public(self, i):
        with self.lock[i]:
            data = super().public(i)
            if data["status"] in ("passed", "ended", "exhausted"):
                state = self.load(i)
                data["result_accounts"] = {
                    role: account["login"] for role, account in state["accounts"].items()
                }
                data["prop_passed"] = (
                    data["status"] == "passed"
                    or bool(data.get("target") and data["base"] + data["pnl"] >= data["target"])
                )
        data["archived_count"] = len(data.pop("archives", []))
        volume = data["settings"].get("prop", {}).get("volume")
        if data["status"] == "setup":
            volume = data.get("margin_report", {}).get("prop_volume")
        data["policy"] = dict(prop_volume=volume or phase_policy.PROP_VOLUME,
                              personal_volume=phase_policy.settings(i,120)["personal"]["volume"],
                              distance=phase_policy.STOP_DISTANCE,
                              target_percent=phase_policy.TARGET_PERCENT[i])
        if data["status"]=="setup":
            for key in ("base","target","inspection","preflights"):
                data.pop(key,None)
            data["day"] = ""
            q = data["quotes"].get("prop",{})
            if q.get("connected"):
                base = q["balance"]
                goal = round(base*(1+phase_policy.TARGET_PERCENT[i]/100),2)
                data["preview"] = dict(balance=base,goal=goal,tp=round(goal-base,2))
            data["preparing"] = len(data["accounts"]) == 2 and (self.preparation_due.get(i)==0 or (i==1 and i not in self.preparation_due))
            if i not in self.preparation_due:
                data.pop("margin_report",None)
        closed = data.get("closed", [])
        data["chain_rows"] = [
            dict(number=n+1, result="L" if pair["prop"]["net"] < 0 else "W",
                 prop_net=pair["prop"]["net"], personal_net=pair["personal"]["net"],
                 day=pair.get("day", "—"), incomplete=pair.get("incomplete",False),
                 operator_adjustment=pair.get("operator_adjustment",False))
            for n,pair in enumerate(closed)]
        data["path"] = "".join(row["result"] for row in data["chain_rows"])
        data["next_position"] = min(data["count"]+1, 5)
        data["required_tp"] = round(max(0,data.get("target",0)-data.get("quotes",{}).get("prop",{}).get("balance",data.get("base",0))),2)
        data["project_net"] = round(data.get("personal_pnl",0)-phase_policy.PREVIOUS_COST[i]+(
            data.get("pnl",0)*phase_policy.PAYOUT_PERCENT[i]/100 if data["status"]=="passed" else 0),2)
        return data

    def step(self, i, source=None):
        with self.lock[i]:
            s = self.load(i)
            if s["status"] == "paired" and s.get("exit_only"):
                for role in ROLES:
                    if not s["quotes"].get(role,{}).get("connected"):
                        self.check(i,s,role)
                self.save(i,s)
            if s["status"] == "review":
                if self.clock() >= self.review_due.get(i,0):
                    self.reconcile(i)
                return
            if s["status"] == "setup":
                if self.running_trial() or s.get("binding_error"):
                    return
                if all(r in s["accounts"] for r in ROLES) and (i == 1 or s.get("monitoring") or self.preparation_due.get(i) == 0):
                    if self.clock() >= self.preparation_due.get(i,0):
                        self.check_margin(i)
                        return
            if s["status"] in ("setup", "passed", "ended", "exhausted", "day_limit"):
                due = [role for role in s["accounts"]
                       if self.clock() - s["quotes"].get(role, {}).get("checked", 0) >= 15]
                for role in due:
                    self.check(i, s, role)
                if due:
                    self.save(i, s)
                if s["status"] == "setup":
                    return
        with self.lock[i]:
            s = self.load(i)
            if s.get("automatic_policy") and s["status"] in ("armed","day_limit"):
                if self.clock()-s.get("market_checked",0) >= 15:
                    try:
                        spec = self.market(i, self.load(i))
                        require(spec["day"] >= s["day"])
                        s["market_checked"] = self.clock()
                        self.save(i,s)
                        if spec["day"] > s["day"]:
                            self.next_day(i,spec["day"])
                    except Exception:
                        self.halt(i,s,"broker day unavailable or inconsistent")
                        return
                if self.load(i)["status"] == "day_limit":
                    return
        return super().step(i, source)

    def start(self, i, settings, day):
        # The manual journal survives switching runtimes. Never ignore an open trial.
        require(not self.running_trial())
        require(settings["prop"]["symbol"].strip() == "XAUUSD"
                and settings["personal"]["symbol"].strip() == "XAUUSD")
        # Enforce the phase's documented per-trade risk ceiling as well as Direct's daily checks.
        with self.lock[i]:
            s = self.load(i)
            require(self.refresh(i, s))
            require(0 < float(settings["prop"]["sl"]) <= round(s["quotes"]["prop"]["balance"] * .02,2))
            super().start(i, settings, day)


if __name__ == "__main__":
    main(Chain, "dashboard.sqlite")
