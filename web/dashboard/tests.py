import datetime
from decimal import Decimal

import pandas as pd
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone
from market.models import Instrument, Quote

from . import analysis


def frame(closes):
    index = pd.date_range("2026-01-01", periods=len(closes), freq="D")
    df = pd.DataFrame({"close": closes, "high": closes, "low": closes, "volume": 10.0}, index=index)
    df["return"] = df["close"].pct_change()
    return df


class AnalysisTests(SimpleTestCase):
    def test_summary_returns_and_drawdown(self):
        """Zmiana w okresie liczona jest od pierwszego zamknięcia, obsunięcie od najwyższego szczytu."""
        summary = analysis.summarize(frame([100.0, 120.0, 90.0, 110.0]), periods_per_year=252)
        self.assertAlmostEqual(summary.period_return_pct, 10.0)
        self.assertAlmostEqual(summary.change_1d_pct, (110 / 90 - 1) * 100)
        self.assertAlmostEqual(summary.max_drawdown_pct, -25.0)

    def test_single_quote_has_no_change_or_volatility(self):
        """Przy jednym notowaniu zmiana dzienna i zmienność są nieokreślone."""
        summary = analysis.summarize(frame([100.0]), periods_per_year=365)
        self.assertIsNone(summary.change_1d_pct)
        self.assertIsNone(summary.volatility_pct)

    def test_normalized_series_start_at_100(self):
        """Każdy instrument po normalizacji zaczyna od 100, niezależnie od poziomu ceny."""
        result = analysis.normalized({"A": frame([50.0, 75.0])["close"], "B": frame([2.0, 1.0])["close"]})
        self.assertEqual(list(result.iloc[0]), [100.0, 100.0])
        self.assertEqual(list(result.iloc[1]), [150.0, 50.0])

    def test_correlation_uses_only_common_days(self):
        """Korelacja liczona jest tylko na dniach notowanych przez oba instrumenty."""
        crypto = frame([1.0, 2.0, 4.0, 2.0, 3.0])["close"]
        stock = crypto.drop(crypto.index[1]) * 10
        corr = analysis.returns_correlation({"crypto": crypto, "stock": stock})
        self.assertAlmostEqual(corr.loc["crypto", "stock"], 1.0)


class DashboardViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        today = timezone.localdate()
        cls.instruments = []
        for symbol, kind in [("AAA", Instrument.Type.STOCK), ("BBBUSDT", Instrument.Type.CRYPTO)]:
            instrument = Instrument.objects.create(symbol=symbol, name=symbol, instrument_type=kind, currency="USD")
            Quote.objects.bulk_create(
                Quote(
                    instrument=instrument, trade_date=today - datetime.timedelta(days=d), open=Decimal(100 + d),
                    high=Decimal(105 + d), low=Decimal(95 + d), close=Decimal(100 + d), volume=Decimal(1000),
                    source="test",
                )
                for d in range(120)
            )
            cls.instruments.append(instrument)

    def test_index_shows_table_and_charts(self):
        """Przegląd zawiera tabelę instrumentów, wykres porównawczy i mapę korelacji."""
        response = self.client.get(reverse("dashboard:index"), {"days": 90})
        self.assertContains(response, "AAA")
        self.assertContains(response, "Porównanie wyników")
        self.assertContains(response, "Korelacja dziennych stóp zwrotu")
        self.assertContains(response, "cdn.plot.ly")

    def test_index_without_data_shows_hint(self):
        """Bez notowań przegląd podpowiada, jak pobrać dane collectorem."""
        Quote.objects.all().delete()
        response = self.client.get(reverse("dashboard:index"))
        self.assertContains(response, "python -m collector fetch")

    def test_invalid_period_falls_back_to_default(self):
        """Nieobsługiwany okres w adresie daje okres domyślny zamiast błędu."""
        response = self.client.get(reverse("dashboard:index"), {"days": "abc"})
        self.assertEqual(response.context["days"], 180)

    def test_instrument_detail_shows_stats_and_charts(self):
        """Strona instrumentu zawiera statystyki oraz wykres ceny ze średnimi i wykres wolumenu."""
        response = self.client.get(reverse("dashboard:instrument_detail", args=[self.instruments[0].pk]))
        self.assertContains(response, "Zmienność roczna")
        self.assertContains(response, "SMA 50")
        self.assertContains(response, "Wolumen dzienny")

    def test_unknown_instrument_returns_404(self):
        """Nieistniejący instrument daje odpowiedź 404."""
        response = self.client.get(reverse("dashboard:instrument_detail", args=[999999]))
        self.assertEqual(response.status_code, 404)
