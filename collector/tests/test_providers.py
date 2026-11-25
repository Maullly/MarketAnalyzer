import datetime
from decimal import Decimal
from unittest import TestCase

from collector.providers.base import Bar
from collector.providers.binance import parse_klines
from collector.providers.yahoo import parse_chart

# Fragment rzeczywistej odpowiedzi Binance dla BTCUSDT, świeca z 2026-11-24 (UTC).
BINANCE_ROW = [
    1795478400000, "61270.92000000", "61682.01000000", "59260.00000000", "59832.00000000",
    "19707.39868000", 1795564799999, "1185999299.52", 4852266, "10226.77", "615569534.97", "0",
]

# Skrócona odpowiedź Yahoo dla CDR.WA: sesja z 2026-11-25 (czas warszawski), następna bez wartości.
YAHOO_RESULT = {
    "meta": {"symbol": "CDR.WA", "exchangeTimezoneName": "Europe/Warsaw"},
    "timestamp": [1795593600, 1795680000],
    "indicators": {
        "quote": [
            {
                "open": [268.0, None],
                "high": [273.29998779296875, None],
                "low": [263.0, None],
                "close": [269.5, None],
                "volume": [69979, None],
            }
        ]
    },
}


class BinanceParserTests(TestCase):
    def test_kline_is_parsed_to_bar(self):
        """Świeca Binance daje notowanie z datą w UTC i dokładnymi wartościami dziesiętnymi."""
        (bar,) = parse_klines([BINANCE_ROW])
        self.assertEqual(bar.trade_date, datetime.date(2026, 11, 24))
        self.assertEqual(bar.close, Decimal("59832.00000000"))
        self.assertEqual(bar.volume, Decimal("19707.39868000"))


class YahooParserTests(TestCase):
    def test_chart_is_parsed_with_rounding_and_gaps_skipped(self):
        """Ceny są zaokrąglane do czterech miejsc, a sesja z brakującymi wartościami jest pomijana."""
        bars = parse_chart(YAHOO_RESULT)
        self.assertEqual(len(bars), 1)
        self.assertEqual(bars[0].trade_date, datetime.date(2026, 11, 25))
        self.assertEqual(bars[0].high, Decimal("273.3000"))
        self.assertEqual(bars[0].volume, Decimal("69979"))


class BarConsistencyTests(TestCase):
    def test_close_above_high_is_inconsistent(self):
        """Zamknięcie powyżej maksimum dnia oznacza notowanie niespójne."""
        bar = Bar(datetime.date(2026, 11, 24), Decimal(1), Decimal(2), Decimal(1), Decimal(3), Decimal(0))
        self.assertFalse(bar.is_consistent())
