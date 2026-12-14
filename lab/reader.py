"""Run in Windows Python with MetaTrader5. Only stdin carries credentials."""

import json
import sys


def inspect(mt, terminal, c):
    try:
        if not mt.initialize(
            terminal,
            login=int(c["login"]),
            server=c["server"],
            password=c["password"],
            timeout=15000,
            portable=True,
        ):
            raise ValueError()
        account = mt.account_info()
        info = mt.terminal_info()
        if not info or not info.connected or not account or account.trade_allowed:
            raise ValueError()
        if str(account.login) != c["login"] or account.server != c["server"]:
            raise ValueError()
        return dict(
            connected=True,
            login=str(account.login),
            server=account.server,
            kind={0: "demo", 1: "contest", 2: "real"}[account.trade_mode],
            currency=account.currency,
            balance=account.balance,
            equity=account.equity,
        )
    finally:
        mt.shutdown()


if __name__ == "__main__":
    try:
        import MetaTrader5 as mt

        print(json.dumps(inspect(mt, *json.load(sys.stdin))))
    except Exception:
        sys.exit(1)
