"""Read-only input ports. No order transport."""

import http.client
import json
import math
import os
from pathlib import Path
import subprocess

HPR_SHA = "87f9ba7dbbe0a5b070a27a8097a15f9e0c18f878"


def chart():
    if os.getenv("TWOSIDES_SIGNAL") == "immediate":
        from . import immediate
        return immediate.chart()
    # Trusted local HPR Test, never forward an operator header through redirects.
    conn = http.client.HTTPConnection(
        "127.0.0.1", int(os.environ["HPR_TEST_PORT"]), timeout=4
    )
    try:
        conn.request(
            "GET",
            "/research/chart?limit=30&strategy=immediate",
            headers={"X-HPR-User": os.environ["HPR_TEST_USER"]},
        )
        res = conn.getresponse()
        if res.status != 200:
            raise ValueError()
        return json.loads(res.read(262144))
    finally:
        conn.close()


def signal(payload, now, strategy="immediate"):
    if strategy not in ("immediate", "spike") or payload["strategy"] != strategy:
        raise ValueError("Unexpected signal strategy")
    fields = ("impulse_time",) if strategy == "spike" else ("first_time", "impulse_time", "third_time")
    kind = "spike" if strategy == "spike" else "p_gap"
    closed = [c for c in payload["candles"] if c["is_open"] in (0, False)]
    if len(closed) < len(fields):
        return None
    stamps = [c["time"] for c in closed[-len(fields):]]
    t = stamps[-1]
    if (
        type(t) != int
        or t % 60
        or stamps != list(range(t - 60 * (len(fields) - 1), t + 60, 60))
        or not t + 60 <= now < t + 120
    ):
        return None
    matches = [
        e
        for e in payload["events"]
        if e.get("qualified") is True
        and e.get("kind", "p_gap") == kind
        and e.get("strategy", "immediate") == strategy
        and e.get("confirmed_at") == t + 60
        and [e.get(key) for key in fields] == stamps
    ]
    if len(matches) != 1:
        return None
    return t + 60, {"bull": "BUY", "bear": "SELL"}[matches[0]["direction"]]


def read_account(phase, role, credentials):
    slot = f"MT5_{phase}_{role.upper()}"
    terminal = os.environ[slot]
    if (
        sum(
            os.environ.get(f"MT5_{i}_{r}", "").casefold() == terminal.casefold()
            for i in (1, 2, 3)
            for r in ("PROP", "PERSONAL")
        )
        != 1
    ):
        raise ValueError("terminal path conflict")
    cmd = json.loads(os.environ["MT5_READER_CMD"])
    if not isinstance(cmd, list) or not cmd or not terminal:
        raise ValueError()
    result = subprocess.run(
        cmd,
        input=json.dumps([terminal, credentials]).encode(),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=25,
        check=True,
        cwd=Path(__file__).parent,
    )
    return json.loads(result.stdout)


def validated(c, data):
    if (
        str(data["login"]) != c["login"]
        or data["server"] != c["server"]
        or data["connected"] is not True
        or data["kind"] not in ("demo", "real", "contest")
        or not isinstance(data["currency"], str)
        or not data["currency"]
        or any(
            type(data[f]) not in (int, float) or not math.isfinite(data[f])
            for f in ("balance", "equity")
        )
    ):
        raise ValueError()
    return {f: data[f] for f in ("kind", "currency", "balance", "equity")}
