import datetime
from decimal import Decimal
from unittest import mock

from django.test import TestCase
from market.models import FetchRun, Instrument

from collector.__main__ import main
from collector.providers import Bar, ProviderError


class StubProvider:
    """Dostawca testowy: dla symboli z `failing` zgłasza błąd, pozostałym zwraca jedno notowanie."""

    name = "stub"

    def __init__(self, failing=()):
        self.failing = set(failing)

    def daily_bars(self, symbol, start):
        if symbol in self.failing:
            raise ProviderError(f"brak danych dla {symbol}")
        one = Decimal("1")
        return [Bar(datetime.date(2026, 11, 24), one, one, one, one, one)]


class FetchRunTests(TestCase):
    def setUp(self):
        for symbol in ("AAA", "BBB"):
            Instrument.objects.create(symbol=symbol, name=symbol, instrument_type="stock", currency="USD")

    def fetch(self, provider, *extra):
        with mock.patch("collector.service.provider_for", return_value=provider), \
                mock.patch("collector.__main__.django_setup.setup"):
            return main(["fetch", *extra])

    def test_successful_run_is_recorded_with_trigger(self):
        """Udane pobranie zapisuje przebieg ze źródłem, wynikiem i liczbą notowań."""
        self.assertEqual(self.fetch(StubProvider(), "--trigger", "schedule"), 0)
        run = FetchRun.objects.get()
        self.assertEqual((run.trigger, run.status), (FetchRun.Trigger.SCHEDULE, FetchRun.Status.OK))
        self.assertEqual((run.instruments_ok, run.quotes_saved), (2, 2))
        self.assertIsNotNone(run.finished_at)

    def test_partial_failure_is_recorded_with_errors(self):
        """Błąd części instrumentów daje wynik częściowy i treść błędu w historii."""
        self.assertEqual(self.fetch(StubProvider(failing={"BBB"})), 1)
        run = FetchRun.objects.get()
        self.assertEqual(run.status, FetchRun.Status.PARTIAL)
        self.assertIn("BBB: brak danych dla BBB", run.errors)

    def test_unexpected_error_still_finishes_run(self):
        """Nieoczekiwany wyjątek kończy przebieg jako błąd zamiast zostawiać go w toku."""
        with mock.patch("collector.service.collect", side_effect=RuntimeError("baza niedostępna")):
            self.assertEqual(self.fetch(StubProvider()), 1)
        run = FetchRun.objects.get()
        self.assertEqual(run.status, FetchRun.Status.ERROR)
        self.assertIn("baza niedostępna", run.errors)
