import datetime
from decimal import Decimal
from unittest import TestCase, mock

from collector.providers import yahoo
from collector.providers.base import Bar
from collector.providers import nbp
from collector.providers.base import ProviderError
from collector.providers.binance import parse_hourly_klines, parse_klines
from collector.providers.yahoo import YahooProvider, parse_chart, parse_hourly_chart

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


# Skrócona odpowiedź Yahoo dla AAPL z interwałem 1h: świece 14:30 i 15:30 czasu nowojorskiego
# oraz doklejony punkt zamknięcia sesji o 16:00, który nie jest świecą.
YAHOO_HOURLY_RESULT = {
    "meta": {"symbol": "AAPL", "exchangeTimezoneName": "America/New_York"},
    "timestamp": [1795635000, 1795638600, 1795640400],
    "indicators": {
        "quote": [
            {
                "open": [230.0, 231.0, 231.5],
                "high": [232.0, 232.0, 231.5],
                "low": [229.0, 230.5, 231.5],
                "close": [231.0, 231.5, 231.5],
                "volume": [1000, 2000, 0],
            }
        ]
    },
}


class HourlyParserTests(TestCase):
    def test_binance_hourly_kline_keeps_hour_in_utc(self):
        """Świeca godzinowa Binance ma początek z godziną w UTC."""
        row = [BINANCE_ROW[0] + 3 * 3600 * 1000, *BINANCE_ROW[1:]]
        (bar,) = parse_hourly_klines([row])
        self.assertEqual(bar.timestamp, datetime.datetime(2026, 11, 24, 3, tzinfo=datetime.UTC))

    def test_yahoo_point_off_hour_grid_is_skipped(self):
        """Punkt z bieżącą ceną spoza siatki świec (16:00 przy świecach o 14:30 i 15:30) jest pomijany."""
        bars = parse_hourly_chart(YAHOO_HOURLY_RESULT)
        self.assertEqual([b.timestamp.strftime("%H:%M") for b in bars], ["19:30", "20:30"])
        self.assertEqual(bars[0].timestamp.tzinfo, datetime.UTC)

    def test_yahoo_hourly_start_is_limited_to_available_history(self):
        """Zapytanie o świece godzinowe sprzed limitu Yahoo zaczyna się od najstarszej dostępnej chwili."""
        old = datetime.datetime(2020, 1, 1, tzinfo=datetime.UTC)
        response = {"chart": {"result": [YAHOO_HOURLY_RESULT]}}
        with mock.patch.object(yahoo, "get_json", return_value=response) as get_json:
            YahooProvider().hourly_bars("AAPL", old)
        params = get_json.call_args.args[1]
        oldest = datetime.datetime.now(datetime.UTC) - yahoo.HOURLY_HISTORY_LIMIT
        self.assertEqual(params["interval"], "1h")
        self.assertAlmostEqual(params["period1"], oldest.timestamp(), delta=60)


class SearchTests(TestCase):
    def test_yahoo_search_keeps_supported_types_with_full_name(self):
        """Wyszukiwarka Yahoo daje akcje, ETF, indeksy i kryptowaluty z pełną nazwą, pomija kontrakty terminowe."""
        data = {"quotes": [
            {"symbol": "PKN.WA", "shortname": "PKN C.XWAR PLN", "longname": "Orlen S.A.", "quoteType": "EQUITY",
             "exchDisp": "WSE"},
            {"symbol": "BTC=F", "shortname": "Bitcoin Futures", "quoteType": "FUTURE", "exchDisp": "CME"},
            {"symbol": "IBIT", "shortname": "iShares Bitcoin Trust ETF", "quoteType": "ETF", "exchDisp": "NASDAQ"},
            {"symbol": "BTC-USD", "shortname": "Bitcoin USD", "quoteType": "CRYPTOCURRENCY", "exchDisp": "CCC"},
        ]}
        hits = yahoo.parse_search(data)
        self.assertEqual(
            [(h.symbol, h.name, h.instrument_types) for h in hits],
            [("PKN.WA", "Orlen S.A.", ("stock",)), ("IBIT", "iShares Bitcoin Trust ETF", ("stock", "index")),
             ("BTC-USD", "Bitcoin USD", ("crypto",))],
        )

    def run_search(self, query, instrument_type, hits, pairs=()):
        from collector import search

        yahoo_provider = mock.Mock(search=mock.Mock(return_value=hits))
        binance_provider = mock.Mock(existing_pairs=mock.Mock(return_value=set(pairs)))
        with mock.patch.dict(search.PROVIDERS, {"stock": yahoo_provider, "crypto": binance_provider}):
            return [(r.symbol, r.instrument_type, r.display_name) for r in search.search(query, instrument_type)]

    def test_suggestions_are_limited_to_chosen_type(self):
        """Przy akcjach nie ma kryptowalut, a przy kryptowalutach kryptowaluta z Yahoo staje się parą Binance."""
        from collector.providers.base import SearchHit

        hits = [
            SearchHit("ETH-USD", "Ethereum USD", ("crypto",), "CCC"),
            SearchHit("ETHA", "iShares Ethereum Trust ETF", ("stock", "index"), "NASDAQ"),
        ]
        self.assertEqual(self.run_search("ethereum", "stock", hits), [("ETHA", "stock", "ETHA")])
        self.assertEqual(
            self.run_search("ethereum", "crypto", hits, {"ETHUSDT"}), [("ETHUSDT", "crypto", "Ethereum")]
        )

    def test_only_first_listing_of_company_is_suggested(self):
        """Z kilku notowań tej samej spółki zostaje pierwsze (główne), np. XTB.WA, a nie 9PR.DU."""
        from collector.providers.base import SearchHit

        hits = [
            SearchHit("XTB.WA", "XTB S.A.", ("stock",), "WSE"),
            SearchHit("9PR.DU", "XTB SA", ("stock",), "Dusseldorf Stock Exchange"),
        ]
        self.assertEqual(self.run_search("xtb", "stock", hits), [("XTB.WA", "stock", "XTB")])


# Rzeczywista odpowiedź API NBP dla USD z 2026-11-26..2026-11-30 (bez weekendu).
NBP_RESPONSE = {
    "table": "A", "currency": "dolar amerykański", "code": "USD",
    "rates": [
        {"no": "230/A/NBP/2026", "effectiveDate": "2026-11-26", "mid": 4.0835},
        {"no": "231/A/NBP/2026", "effectiveDate": "2026-11-27", "mid": 4.0754},
        {"no": "232/A/NBP/2026", "effectiveDate": "2026-11-30", "mid": 4.1031},
    ],
}


class NbpTests(TestCase):
    def test_response_is_parsed_to_rates(self):
        """Odpowiedź NBP daje kursy z dniem publikacji i dokładną wartością dziesiętną."""
        rates = nbp.parse_rates(NBP_RESPONSE)
        self.assertEqual([r.rate_date.day for r in rates], [26, 27, 30])
        self.assertEqual(rates[0].rate_pln, Decimal("4.0835"))

    def test_long_period_is_split_and_days_without_table_are_empty(self):
        """Okres dłuższy niż limit API idzie kilkoma zapytaniami, a odpowiedź „Brak danych” to brak kursów."""
        responses = [NBP_RESPONSE, ProviderError("HTTP 404 z https://api.nbp.pl: 404 NotFound - Brak danych")]
        with mock.patch.object(nbp, "get_json", side_effect=responses) as get_json:
            rates = nbp.NbpProvider().rates("USD", datetime.date(2026, 7, 1), datetime.date(2026, 11, 30))
        self.assertEqual(len(rates), 3)
        first, second = (call.args[0] for call in get_json.call_args_list)
        self.assertIn("/usd/2026-07-01/2026-09-28/", first)
        self.assertIn("/usd/2026-09-29/2026-11-30/", second)

    def test_unknown_currency_is_an_error(self):
        """Waluta spoza tabeli NBP daje błąd dostawcy z kodem waluty."""
        with mock.patch.object(nbp, "get_json", side_effect=ProviderError("HTTP 404 z https://api.nbp.pl: 404 NotFound")):
            with self.assertRaisesRegex(ProviderError, "NBP nie podaje kursu XYZ"):
                nbp.NbpProvider().rates("XYZ", datetime.date(2026, 11, 1), datetime.date(2026, 11, 30))
