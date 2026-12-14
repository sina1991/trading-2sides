"""Small XAUUSD feed matching hprtest's SpikeConfig defaults. No order I/O."""
from datetime import datetime
import http.client
import json
import math
import threading
import time

_lock = threading.Lock()
_cached = None
_until = 0


class FeedPending(ValueError):
    """Retryable absence of a usable market snapshot."""


def parse(raw):
    if type(raw["isOpen"]) is not bool:
        raise ValueError("invalid state")
    dt = datetime.fromisoformat(raw["openTime"].replace("Z", "+00:00"))
    if dt.tzinfo is None or dt.microsecond or dt.timestamp() % 60:
        raise ValueError("invalid M1 time")
    bar = dict(time=int(dt.timestamp()), is_open=raw["isOpen"])
    for k in ("open", "high", "low", "close"):
        if isinstance(raw[k], bool):
            raise ValueError("boolean price")
        n = float(raw[k])
        if not math.isfinite(n) or n <= 0:
            raise ValueError("invalid price")
        bar[k] = n
    if not all(bar["low"] <= bar[k] <= bar["high"] for k in ("open", "close")):
        raise ValueError("invalid range")
    return bar


def build(rows, now):
    if not isinstance(rows, list) or not 3 <= len(rows) <= 31:
        raise ValueError("invalid batch")
    bars = sorted(map(parse, rows), key=lambda x: x["time"])
    if len(set(c["time"] for c in bars)) != len(bars) or any(
        c["is_open"] for c in bars[:-1]
    ) or bars[-1]["time"] > now:
        raise ValueError("ambiguous time series")
    closed = [c for c in bars if not c["is_open"]][-3:]
    end = int(now // 60) * 60
    if [c["time"] for c in closed] != [end - 180, end - 120, end - 60]:
        raise FeedPending("M1_PENDING")
    a, b, c = closed
    height = b["high"] - b["low"]
    events = []
    bull = c["low"] > a["high"]
    bear = c["high"] < a["low"]
    if (bull or bear) and height > 0:
        body = b["close"] - b["open"]
        edge = b["close"] - b["low"] if bull else b["high"] - b["close"]
        if (body if bull else -body) / height >= 0.6 and edge / height >= 0.75:
            events.append(dict(
                kind="p_gap", strategy="immediate", qualified=True,
                direction="bull" if bull else "bear", confirmed_at=end,
                first_time=a["time"], impulse_time=b["time"], third_time=c["time"],
            ))
    return dict(strategy="immediate", candles=closed, events=events)


def chart():
    global _cached, _until
    with _lock:
        if (time.monotonic() < _until and _cached is not None
                and _cached[0] == int(time.time() // 60)):
            rows = _cached[1]
        else:
            conn = http.client.HTTPSConnection("biquote.io", timeout=5)
            try:
                conn.request("GET", "/api/XAUUSD/ohlc?interval=1m&limit=30",
                             headers={"Accept": "application/json"})
                res = conn.getresponse()
                raw = res.read(1000001)
                if res.status in (408, 429) or 500 <= res.status < 600:
                    raise FeedPending("HTTP_" + str(res.status))
                if res.status != 200 or len(raw) > 1000000:
                    raise ValueError("Biquote response rejected")
                rows = json.loads(raw)["bars"]
            finally:
                conn.close()
        result = build(rows, time.time())
        if _cached is None or rows is not _cached[1]:
            _cached, _until = (result["candles"][-1]["time"] // 60 + 1, rows), time.monotonic() + 10
        return result


if __name__ == "__main__":
    data = chart()
    print("XAUUSD Immediate: latest closed M1 (UTC epoch)", data["candles"][-1]["time"])
