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


class FeedRejected(ValueError):
    """Feed response that requires operator attention."""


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


def is_spike(bar, bull):
    height = bar["high"] - bar["low"]
    body = bar["close"] - bar["open"]
    edge = bar["close"] - bar["low"] if bull else bar["high"] - bar["close"]
    return height > 0 and (body if bull else -body) / height >= 0.6 and edge / height >= 0.75


def build(rows, now, strategy="immediate"):
    if strategy not in ("immediate", "spike"):
        raise ValueError("Unknown strategy")
    minutes = 1 if strategy == "spike" else 3
    if not isinstance(rows, list) or len(rows) > 31:
        raise FeedPending("M1_INVALID_BATCH")
    if len(rows) < minutes:
        raise FeedPending("M1_PENDING")
    try:
        bars = sorted(map(parse, rows), key=lambda x: x["time"])
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise FeedPending("M1_INVALID_BAR") from exc
    if len(set(c["time"] for c in bars)) != len(bars) or any(
        c["is_open"] for c in bars[:-1]
    ) or bars[-1]["time"] > now:
        raise FeedPending("M1_INCONSISTENT")
    closed = [c for c in bars if not c["is_open"]][-minutes:]
    end = int(now // 60) * 60
    if [c["time"] for c in closed] != list(range(end - 60 * minutes, end, 60)):
        raise FeedPending("M1_PENDING")
    events = []
    if strategy == "spike":
        bar = closed[0]
        bull = bar["close"] > bar["open"]
        if is_spike(bar, bull):
            events.append(dict(kind="spike", strategy=strategy, qualified=True,
                               direction="bull" if bull else "bear", confirmed_at=end,
                               impulse_time=bar["time"]))
    else:
        a, b, c = closed
        bull = c["low"] > a["high"]
        bear = c["high"] < a["low"]
        if (bull or bear) and is_spike(b, bull):
            events.append(dict(kind="p_gap", strategy=strategy, qualified=True,
                               direction="bull" if bull else "bear", confirmed_at=end,
                               first_time=a["time"], impulse_time=b["time"], third_time=c["time"]))
    return dict(strategy=strategy, candles=closed, events=events)


def chart(strategy="immediate"):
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
                if res.status != 200:
                    raise FeedRejected("HTTP_" + str(res.status))
                if len(raw) > 1000000:
                    raise FeedPending("M1_RESPONSE_TOO_LARGE")
                try:
                    rows = json.loads(raw)["bars"]
                except (KeyError, TypeError, ValueError) as exc:
                    raise FeedPending("M1_INVALID_RESPONSE") from exc
            finally:
                conn.close()
        result = build(rows, time.time(), strategy)
        if _cached is None or rows is not _cached[1]:
            _cached, _until = (result["candles"][-1]["time"] // 60 + 1, rows), time.monotonic() + 10
        return result


if __name__ == "__main__":
    data = chart()
    print("XAUUSD Immediate: latest closed M1 (UTC epoch)", data["candles"][-1]["time"])
