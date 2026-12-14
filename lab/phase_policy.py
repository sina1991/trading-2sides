"""Defaults taken from TwoSides.html. Money comes from broker observations."""
PROP_VOLUME = 0.8
PERSONAL_RATIO = {1: 12.5, 2: 22.5, 3: 33.75}
STOP_DISTANCE = 1.50
TARGET_PERCENT = {1: 8, 2: 5, 3: 6}
PREVIOUS_COST = {1: 50, 2: 110, 3: 177.5}
PAYOUT_PERCENT = {1: 0, 2: 0, 3: 80}
DEVIATION = 30


def settings(i, loss):
    personal_volume = round(PROP_VOLUME * PERSONAL_RATIO[i] / 100, 2)
    return dict(prop=dict(symbol="XAUUSD", volume=PROP_VOLUME, sl=loss, deviation=DEVIATION),
                personal=dict(symbol="XAUUSD", volume=personal_volume, deviation=DEVIATION))
