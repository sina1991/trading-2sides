"""Run with the pinned hprtest checkout on PYTHONPATH."""

from pathlib import Path
import subprocess
from dataclasses import asdict
from hpr.backtest import spike
from hpr.backtest.replay import run_spike, Config
from lab.feeds import signal, HPR_SHA

root = Path(spike.__file__).resolve().parents[2]
assert (
    subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    == HPR_SHA
)
for direction in (1, -1):
    bars = [
        spike.Candle(420, 100, 101, 99, 100),
        spike.Candle(480, 100, 106, 100, 105),
        spike.Candle(540, 105, 107, 104, 106),
    ]
    if direction == -1:
        bars = [
            spike.Candle(c.time, 200 - c.open, 200 - c.low, 200 - c.high, 200 - c.close)
            for c in bars
        ]
    orders = run_spike(
        bars, Config(), spike.SpikeConfig(), "immediate", liquidate=False
    )["pending_orders"]
    assert (
        len(orders) == 1
        and orders[0]["type"] == "market"
        and orders[0]["direction"] == direction
    )
    data = dict(
        candles=[dict(asdict(c), is_open=False) for c in bars],
        strategy="immediate",
        events=spike.scan(bars)["events"],
    )
    assert signal(data, 600) == (
        orders[0]["signal_time"],
        "BUY" if direction == 1 else "SELL",
    )
    data["candles"][-1]["is_open"] = True
    assert signal(data, 600) is None
print("PASS hprtest", HPR_SHA)

# Compare the standalone input directly against the pinned HPR detector.
from lab import immediate
from datetime import datetime, timezone
from random import Random

rng = Random(23)
counts = {None:0, "BUY":0, "SELL":0}
for _ in range(2500):
    bars = []
    rows = []
    for stamp in (420,480,540):
        low = rng.randrange(90,110)
        high = low + rng.randrange(0,11)
        bar = spike.Candle(stamp,rng.randint(low,high),high,low,rng.randint(low,high))
        bars.append(bar)
        row = asdict(bar)
        row["openTime"] = datetime.fromtimestamp(row.pop("time"),timezone.utc).isoformat()
        rows.append(dict(row,isOpen=False))
    payload = immediate.build(rows,600)
    expected = signal(dict(payload,events=spike.scan(bars)["events"]),600)
    counts[expected[1] if expected else None] += 1
    assert signal(payload,600) == expected
assert all(counts.values())
print("PASS standalone Immediate", counts)
