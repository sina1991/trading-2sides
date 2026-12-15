import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch
from lab import mt5_worker as worker


def tick(stamp, bid=3705.98):
    return NS(time=stamp//1000, time_msc=stamp, bid=bid, ask=bid+.15)


class Quotes(unittest.TestCase):
    def read(self, ticks, demo=True):
        self.report = {}
        values = iter(ticks)
        mt = NS(symbol_info_tick=lambda symbol: next(values,ticks[-1]))
        with patch.object(worker, "time") as clock:
            clock.time.return_value = 10000.447
            clock.monotonic.side_effect = range(20)
            return worker.quote(mt, "XAUUSD", self.report, demo)

    def test_demo_clock(self):
        latest = tick(17200300)
        self.assertIs(self.read([None,tick(0,0),tick(17200000),latest]),latest)
        self.assertEqual(self.report["offset_seconds"],7200)

    def test_frozen_and_stale(self):
        for ticks in ([tick(17200000)], [tick(0,0)], [tick(17180000)],
                      [tick(17205000)], [tick(17200500),tick(17200400)]):
            with self.assertRaises(ValueError):
                self.read(ticks)

    def test_utc_and_non_demo(self):
        self.read([tick(0,0),tick(10000000)])
        self.assertEqual(self.report["offset_seconds"],0)
        with self.assertRaises(ValueError):
            self.read([tick(17200000),tick(17200200)],False)
