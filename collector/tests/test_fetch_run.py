import datetime
from decimal import Decimal
from unittest import mock

from django.test import TestCase
from market.models import Alert, ExchangeRate, FetchRun, Instrument, IntradayQuote, Quote

from collector.__main__ import main
from collector.providers import Bar, IntradayBar, ProviderError
from collector.providers.nbp import Rate


class StubProvider:
    """Dostawca testowy: dla symboli z `failing` zgłasza błąd, pozostałym zwraca jedno notowanie w interwale."""

    name = "stub"

    def __init__(self, failing=(), failing_hourly=()):
        self.failing = set(failing)
        self.failing_hourly = set(failing_hourly)

    def daily_bars(self, symbol, start):
        if symbol in self.failing:
            raise ProviderError(f"brak danych dla {symbol}")
        one = Decimal("1")
        return [Bar(datetime.date(2026, 11, 24), one, one, one, one, one)]

    def hourly_bars(self, symbol, start):
        if symbol in self.failing | self.failing_hourly:
            raise ProviderError(f"brak świec dla {symbol}")
        one = Decimal("1")
        return [IntradayBar(datetime.datetime(2026, 11, 24, 9, tzinfo=datetime.UTC), one, one, one, one, one)]


class StubRates:
    """Dostawca kursów testowy: jeden kurs na dzień `start`, a dla walut z `failing` błąd."""

    name = "stub"

    def __init__(self, failing=()):
        self.failing = set(failing)
        self.requested = []

    def rates(self, code, start, end):
        self.requested.append(code)
        if code in self.failing:
            raise ProviderError(f"brak kursu {code}")
        return [Rate(start, Decimal("4"))]


class FetchRunTests(TestCase):
    def setUp(self):
        for symbol in ("AAA", "BBB"):
            Instrument.objects.create(symbol=symbol, name=symbol, instrument_type="stock", currency="USD")

    def fetch(self, provider, *extra, rates=None):
        with mock.patch("collector.service.provider_for", return_value=provider), \
                mock.patch("collector.service.RATE_PROVIDER", rates or StubRates()), \
                mock.patch("collector.__main__.django_setup.setup"):
            return main(["fetch", *extra])

    def test_successful_run_is_recorded_with_trigger(self):
        """Udane pobranie zapisuje przebieg ze źródłem, wynikiem i liczbą notowań."""
        self.assertEqual(self.fetch(StubProvider(), "--trigger", "schedule"), 0)
        run = FetchRun.objects.get()
        self.assertEqual((run.trigger, run.status), (FetchRun.Trigger.SCHEDULE, FetchRun.Status.OK))
        self.assertEqual((run.instruments_ok, run.quotes_saved), (2, 4))
        self.assertIsNotNone(run.finished_at)

    def test_partial_failure_is_recorded_with_errors(self):
        """Błąd części instrumentów daje wynik częściowy i treść błędu w historii."""
        self.assertEqual(self.fetch(StubProvider(failing={"BBB"})), 1)
        run = FetchRun.objects.get()
        self.assertEqual(run.status, FetchRun.Status.PARTIAL)
        self.assertIn("BBB 1d: brak danych dla BBB", run.errors)

    def test_run_ends_with_summary_line(self):
        """Pobieranie kończy się jedną linią podsumowania z liczbą instrumentów i notowań."""
        with self.assertLogs("collector.summary", "INFO") as logs:
            self.fetch(StubProvider(failing={"BBB"}))
        self.assertEqual(
            logs.output,
            ["INFO:collector.summary:Pobrano notowania instrumentów: 1 z 2, zapisano notowań: 2, z błędem: 1"],
        )

    def test_interval_option_limits_fetch_to_daily_quotes(self):
        """Opcja --interval 1d pobiera tylko notowania dzienne."""
        self.assertEqual(self.fetch(StubProvider(), "--interval", "1d"), 0)
        self.assertEqual((Quote.objects.count(), IntradayQuote.objects.count()), (2, 0))

    def test_hourly_failure_marks_instrument_as_failed(self):
        """Błąd samych świec godzinowych oznacza instrument jako nieudany, a notowania dzienne są zapisane."""
        self.assertEqual(self.fetch(StubProvider(failing_hourly={"BBB"})), 1)
        run = FetchRun.objects.get()
        self.assertEqual((run.status, run.instruments_ok, run.instruments_failed), (FetchRun.Status.PARTIAL, 1, 1))
        self.assertIn("BBB 1h: brak świec dla BBB", run.errors)
        self.assertEqual(Quote.objects.filter(instrument__symbol="BBB").count(), 1)

    def test_met_alert_is_triggered_once_and_logged(self):
        """Spełniony alert jest wyzwalany po pobraniu z komunikatem w logu, a kolejne pobranie go nie powtarza."""
        alert = Alert.objects.create(
            instrument=Instrument.objects.get(symbol="AAA"), condition=Alert.Condition.PRICE_ABOVE, threshold=1
        )
        Alert.objects.create(
            instrument=alert.instrument, condition=Alert.Condition.PRICE_BELOW, threshold=Decimal("0.5")
        )
        with self.assertLogs("collector", "WARNING") as logs:
            self.fetch(StubProvider())
        self.assertEqual(logs.output, ["WARNING:collector:Alert AAA: cena co najmniej 1 USD (obecnie 1 USD)"])
        alert.refresh_from_db()
        self.assertEqual(alert.triggered_value, 1)
        self.assertEqual(Alert.objects.filter(triggered_at__isnull=True).count(), 1)
        with self.assertNoLogs("collector", "WARNING"):
            self.fetch(StubProvider())

    def test_unexpected_error_still_finishes_run(self):
        """Nieoczekiwany wyjątek kończy przebieg jako błąd zamiast zostawiać go w toku."""
        with mock.patch("collector.service.collect", side_effect=RuntimeError("baza niedostępna")):
            self.assertEqual(self.fetch(StubProvider()), 1)
        run = FetchRun.objects.get()
        self.assertEqual(run.status, FetchRun.Status.ERROR)
        self.assertIn("baza niedostępna", run.errors)

    def test_fetch_saves_rates_of_quote_and_display_currencies(self):
        """Pobranie zapisuje kursy NBP walut notowań i walut wyświetlania, bez złotego i stablecoinów."""
        Instrument.objects.create(symbol="BTCUSDT", name="BTC", instrument_type="crypto", currency="USDT")
        rates = StubRates()
        self.assertEqual(self.fetch(StubProvider(), rates=rates), 0)
        self.assertEqual(sorted(rates.requested), ["EUR", "USD"])
        self.assertEqual(ExchangeRate.objects.filter(currency="USD").get().rate_pln, 4)

    def test_rate_failure_is_reported_without_failing_the_run(self):
        """Błąd kursu waluty trafia do logu i kodu wyjścia, ale nie zmienia wyniku pobrania notowań."""
        with self.assertLogs("collector", "ERROR") as logs:
            code = self.fetch(StubProvider(), rates=StubRates(failing={"EUR"}))
        self.assertEqual(code, 1)
        self.assertEqual(logs.output, ["ERROR:collector:Kursy NBP EUR: brak kursu EUR"])
        self.assertEqual(FetchRun.objects.get().status, FetchRun.Status.OK)
