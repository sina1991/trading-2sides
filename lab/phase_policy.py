"""Defaults taken from TwoSides.html. Money comes from broker observations."""
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal, ROUND_DOWN, ROUND_CEILING

PROP_VOLUME = 0.8
PERSONAL_RATIO = {1: 12.5, 2: 22.5, 3: 33.75}
STOP_DISTANCE = 1.50
TARGET_PERCENT = {1: 8, 2: 5, 3: 6}
PREVIOUS_COST = {1: 50, 2: 110, 3: 177.5}
PAYOUT_PERCENT = {1: 0, 2: 0, 3: 80}
DEVIATION = 30
TICK_OFFSET_MINUTES = 120
PERSONAL_GUARD_MARGIN = 5.0
TRADE_RISK_PERCENT = 2
DAILY_RISK_PERCENT = 5
EUROPE_OPEN = time(8)
US_CLOSE = time(17)
LONDON = ZoneInfo("Europe/London")
NEW_YORK = ZoneInfo("America/New_York")


def trading_session(timestamp):
    now = datetime.fromtimestamp(timestamp, timezone.utc)
    day = now.astimezone(LONDON).date()
    opened = datetime.combine(day, EUROPE_OPEN, LONDON)
    closed = datetime.combine(day, US_CLOSE, NEW_YORK)
    return dict(day=day.isoformat(), opens=opened.timestamp(), closes=closed.timestamp(),
                active=day.weekday() < 5 and opened <= now < closed,
                weekday=day.weekday() < 5)


def form_defaults(i):
    return dict(settings=settings(i, None), stop_distance=STOP_DISTANCE,
                tick_offset_minutes=TICK_OFFSET_MINUTES,
                target=TARGET_PERCENT[i], personal_ratio=PERSONAL_RATIO[i],
                trade_risk=TRADE_RISK_PERCENT, daily_risk=DAILY_RISK_PERCENT,
                opens=EUROPE_OPEN.strftime("%H:%M"), closes=US_CLOSE.strftime("%H:%M"))


def risk_settings(i, spec, balance):
    """Cap demo prop volume using the broker's lot grid and SL estimate."""
    loss, step, minimum, maximum, funds = map(
        lambda value: Decimal(str(value)),
        (spec["loss"], spec["volume_step"], spec["volume_min"], spec["volume_max"], balance))
    if not all(value.is_finite() and value > 0 for value in (loss, step, minimum, maximum, funds)):
        raise ValueError("invalid risk inputs")
    baseline = Decimal(str(PROP_VOLUME))
    budget = (funds * Decimal(".02")).quantize(Decimal(".01"), rounding=ROUND_DOWN)
    cap = min(baseline, maximum, budget * baseline / loss)
    volume = (cap / step).to_integral_value(rounding=ROUND_DOWN) * step
    if volume < minimum:
        raise ValueError("minimum volume exceeds risk budget")
    estimate = (loss * volume / baseline).quantize(Decimal(".01"), rounding=ROUND_CEILING)
    cfg = settings(i, float(estimate))
    cfg["prop"]["volume"] = float(volume)
    return cfg


def settings(i, loss):
    personal_volume = round(PROP_VOLUME * PERSONAL_RATIO[i] / 100, 2)
    return dict(prop=dict(symbol="XAUUSD", volume=PROP_VOLUME, sl=loss, deviation=DEVIATION),
                personal=dict(symbol="XAUUSD", volume=personal_volume, deviation=DEVIATION))
