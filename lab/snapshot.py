"""Standalone connection probe for embedded Windows Python. No trading APIs."""
import json
import os
import sys


def snapshot(mt, terminal, c):
    if not os.path.isfile(terminal):
        return {"failure": "TERMINAL_MISSING"}
    try:
        options = {}
        if "password" in c:
            options.update(login=int(c["login"]), server=c["server"], password=c["password"])
        if not mt.initialize(terminal, timeout=40000, portable=True, **options):
            code = mt.last_error()[0]
            return {"failure": "INIT", "code": code if type(code) is int else 0}
        info = mt.terminal_info()
        if not info or not info.connected:
            return {"failure": "TERMINAL_OFFLINE"}
        a = mt.account_info()
        if not a:
            return {"failure": "NO_ACCOUNT"}
        if str(a.login) != c["login"] or a.server != c["server"]:
            return {"failure": "IDENTITY_MISMATCH"}
        return dict(connected=True, login=str(a.login), server=a.server,
                    currency=a.currency, balance=a.balance, equity=a.equity)
    finally:
        mt.shutdown()


if __name__ == "__main__":
    try:
        import MetaTrader5 as mt
    except Exception:
        sys.exit(3)
    try:
        terminal, credentials = json.loads(sys.stdin.buffer.readline(32768))
    except Exception:
        sys.exit(4)
    try:
        result = snapshot(mt, terminal, credentials)
    except Exception:
        sys.exit(6)
    try:
        print(json.dumps(result, allow_nan=False), flush=True)
    except Exception:
        sys.exit(5)
