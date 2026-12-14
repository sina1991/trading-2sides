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
