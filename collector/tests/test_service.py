import datetime
from decimal import Decimal
from unittest import mock

from django.test import TestCase
from market.models import Instrument, IntradayQuote, Quote

from collector import service
from collector.providers import Bar, InstrumentInfo, IntradayBar, ProviderError

DAY = datetime.date(2026, 11, 24)
HOUR = datetime.datetime(2026, 11, 24, 14, tzinfo=datetime.UTC)


def bar(trade_date, close, high="110"):
    return Bar(trade_date, Decimal("100"), Decimal(high), Decimal("90"), Decimal(close), Decimal("5"))


class FakeProvider:
    """Dostawca testowy zwracający z góry zadane notowania i zapamiętujący datę początkową zapytania."""

    name = "fake"

    def __init__(self, bars):
        self.bars = bars
        self.requested_start = None

    def describe(self, symbol):
        return InstrumentInfo(symbol=symbol.upper(), name="Fake Coin", currency="USDT", exchange="Fake")

    def daily_bars(self, symbol, start):
        self.requested_start = start
        return self.bars

    def hourly_bars(self, symbol, start):
        self.requested_start = start
        return self.bars


class CollectTests(TestCase):
    def setUp(self):
        self.instrument = Instrument.objects.create(
            symbol="FAKEUSDT", name="Fake", instrument_type=Instrument.Type.CRYPTO, currency="USDT"
        )

    def run_collect(self, bars, days=None, interval=service.DAILY):
        provider = FakeProvider(bars)
        with mock.patch.object(service, "provider_for", return_value=provider):
            result = service.collect(self.instrument, days, interval)
        return provider, result

    def test_existing_day_is_overwritten(self):
        """Ponowne pobranie tego samego dnia aktualizuje notowanie zamiast tworzyć duplikat."""
        self.run_collect([bar(DAY, "100")])
        self.run_collect([bar(DAY, "105")])
        self.assertEqual(Quote.objects.get().close, Decimal("105"))

    def test_inconsistent_bar_is_skipped(self):
        """Notowanie niespójne jest pomijane, a pozostałe zapisywane."""
        _, result = self.run_collect([bar(DAY, "100"), bar(DAY + datetime.timedelta(days=1), "120")])
        self.assertEqual((result.saved, result.skipped), (1, 1))
        self.assertEqual(Quote.objects.count(), 1)

    def test_next_run_starts_from_last_saved_day(self):
        """Kolejne pobranie zaczyna od ostatniego zapisanego dnia, żeby nadpisać ewentualną niepełną sesję."""
        self.run_collect([bar(DAY, "100")])
        provider, _ = self.run_collect([])
        self.assertEqual(provider.requested_start, DAY)


    def test_hourly_bars_are_saved_and_next_run_starts_from_last_candle(self):
        """Świece godzinowe trafiają do osobnej tabeli, a kolejne pobranie zaczyna od ostatniej zapisanej świecy."""
        one = Decimal("1")
        hourly = [IntradayBar(HOUR + datetime.timedelta(hours=h), one, one, one, one, one) for h in range(3)]
        self.run_collect(hourly, interval=service.HOURLY)
        provider, _ = self.run_collect([], interval=service.HOURLY)
        self.assertEqual(IntradayQuote.objects.count(), 3)
        self.assertEqual(Quote.objects.count(), 0)
        self.assertEqual(provider.requested_start, HOUR + datetime.timedelta(hours=2))


    def test_split_refetches_whole_history(self):
        """Ponownie pobrany ostatni dzień w innej skali (split) powoduje pobranie historii od najstarszego notowania."""
        self.run_collect([bar(DAY - datetime.timedelta(days=5), "100"), bar(DAY, "100")])
        provider = FakeProvider([bar(DAY, "10", high="11")])
        starts = []
        provider.daily_bars = lambda symbol, start: starts.append(start) or provider.bars
        with mock.patch.object(service, "provider_for", return_value=provider):
            service.collect(self.instrument)
        self.assertEqual(starts, [DAY, DAY - datetime.timedelta(days=5)])

    def test_unexpected_response_format_is_provider_error(self):
        """Błąd formatu odpowiedzi dostawcy zamienia się w błąd dostawcy, który nie przerywa innych instrumentów."""
        provider = FakeProvider([])
        provider.daily_bars = mock.Mock(side_effect=KeyError("meta"))
        with mock.patch.object(service, "provider_for", return_value=provider):
            with self.assertRaises(ProviderError):
                service.collect(self.instrument)


class AddInstrumentTests(TestCase):
    def test_instrument_is_created_from_provider_info(self):
        """Nowy instrument dostaje symbol, nazwę i walutę z opisu dostawcy; drugie dodanie jest odrzucane."""
        with mock.patch.object(service, "provider_for", return_value=FakeProvider([])):
            instrument = service.add_instrument("fakeusdt", "crypto")
            with self.assertRaises(ValueError):
                service.add_instrument("fakeusdt", "crypto")
        self.assertEqual((instrument.symbol, instrument.currency), ("FAKEUSDT", "USDT"))
        self.assertEqual(instrument.display_name, "Fake Coin")

    def test_display_name_is_derived_or_taken_from_argument(self):
        """Krótka nazwa: para Binance - waluta bazowa, spółka - nazwa bez formy prawnej, albo podana wprost."""
        from market.naming import display_name_for

        self.assertEqual(display_name_for("BTC/USDT", "BTCUSDT", "crypto"), "BTC")
        self.assertEqual(display_name_for("Apple Inc.", "AAPL", "stock"), "Apple")
        long_name = "Powszechna Kasa Oszczednosci Bank Polski Spólka Akcyjna"
        self.assertEqual(display_name_for(long_name, "PKO.WA", "stock"), "PKO")
        self.assertEqual(display_name_for("WIG20 D.WIND PLN", "WIG20.WA", "index"), "WIG20")
        with mock.patch.object(service, "provider_for", return_value=FakeProvider([])):
            instrument = service.add_instrument("other", "crypto", display_name="Inna")
        self.assertEqual(instrument.display_name, "Inna")
