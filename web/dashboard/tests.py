import datetime
from decimal import Decimal
from unittest import mock

import pandas as pd
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone
from market.models import Alert, ExchangeRate, FetchRun, Instrument, IntradayQuote, Position, Quote

from . import analysis, charts
from .collector_runner import RunResult, parse_log
from .templatetags import market_format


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
        """Bez notowań przegląd podpowiada, żeby pobrać dane przyciskiem."""
        Quote.objects.all().delete()
        response = self.client.get(reverse("dashboard:index"))
        self.assertContains(response, "nie mają notowań w tym okresie")

    def test_instrument_removed_from_view_can_be_restored(self):
        """Usunięcie z widoku chowa instrument na przeglądzie (dane zostają), a lista „Dodaj do widoku” go przywraca."""
        aaa, bbb = self.instruments
        url = reverse("dashboard:overview_visibility", args=[bbb.pk])
        response = self.client.post(url, {"action": "hide"}, follow=True)
        self.assertEqual([row["instrument"] for row in response.context["rows"]], [aaa])
        self.assertEqual(response.context["hidden_from_view"], [bbb])
        self.assertTrue(Instrument.objects.filter(pk=bbb.pk, is_active=True).exists())
        response = self.client.post(url, {"action": "show"}, follow=True)
        self.assertEqual(len(response.context["rows"]), 2)

    def test_all_removed_from_view_shows_hint(self):
        """Gdy wszystkie instrumenty usunięto z widoku, przegląd podpowiada, jak je przywrócić."""
        for instrument in self.instruments:
            self.client.post(reverse("dashboard:overview_visibility", args=[instrument.pk]), {"action": "hide"})
        self.assertContains(self.client.get(reverse("dashboard:index")), "Wszystkie instrumenty usunięto z widoku")

    def test_remove_dialog_offers_full_deletion_back_to_overview(self):
        """Okno usuwania z przeglądu prowadzi do usunięcia całkowitego, po którym wraca na przegląd."""
        aaa = self.instruments[0]
        response = self.client.get(reverse("dashboard:index"))
        self.assertContains(response, f'data-delete-url="{reverse("dashboard:instrument_delete", args=[aaa.pk])}"')
        response = self.client.post(
            reverse("dashboard:instrument_delete", args=[aaa.pk]), {"next": reverse("dashboard:index")}
        )
        self.assertRedirects(response, reverse("dashboard:index"))
        self.assertFalse(Instrument.objects.filter(pk=aaa.pk).exists())

    def test_invalid_period_falls_back_to_default(self):
        """Nieobsługiwany okres w adresie daje okres domyślny zamiast błędu."""
        response = self.client.get(reverse("dashboard:index"), {"days": "abc"})
        self.assertEqual(response.context["days"], 180)

    def test_custom_period_within_range(self):
        """Okres wpisany ręcznie z zakresu jest przyjmowany i oznaczony jako własny; spoza zakresu daje domyślny."""
        response = self.client.get(reverse("dashboard:index"), {"days": "50"})
        self.assertEqual((response.context["days"], response.context["custom_period"]), (50, True))
        self.assertEqual(self.client.get(reverse("dashboard:index"), {"days": "5000"}).context["days"], 180)
        url = reverse("dashboard:instrument_detail", args=[self.instruments[0].pk])
        self.assertEqual(self.client.get(url, {"interval": "1h", "days": "200"}).context["days"], 200)
        self.assertEqual(self.client.get(url, {"interval": "1h", "days": "1000"}).context["days"], 14)

    def test_custom_period_form_keeps_view_settings(self):
        """Formularz własnego okresu na stronie instrumentu zachowuje interwał i rodzaj wykresu."""
        url = reverse("dashboard:instrument_detail", args=[self.instruments[0].pk])
        keep = dict(self.client.get(url, {"chart": "line", "days": "90"}).context["period_keep"])
        self.assertEqual(keep["chart"], "line")
        self.assertNotIn("days", keep)

    def test_short_history_offers_longer_fetch(self):
        """Gdy notowania nie sięgają początku okresu, strona proponuje pobranie dłuższej historii."""
        self.assertIsNone(self.client.get(reverse("dashboard:index"), {"days": "90"}).context.get("history_from"))
        response = self.client.get(reverse("dashboard:index"), {"days": "365"})
        self.assertEqual(response.context["history_from"], timezone.localdate() - datetime.timedelta(days=119))
        self.assertContains(response, "Pobierz historię z 365 dni")
        with mock.patch("dashboard.views.run_collector", return_value=RunResult(ok=True)) as run:
            self.client.post(reverse("dashboard:fetch_quotes"), {"days": "365", "symbol": "AAA"})
        run.assert_called_once_with("fetch", "--trigger", "web", "--symbol", "AAA", "--days", "365", "--interval", "1d")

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

    def test_detail_defaults_to_candles_with_polish_locale(self):
        """Strona instrumentu domyślnie pokazuje świece i ładuje polskie ustawienia wykresów."""
        response = self.client.get(reverse("dashboard:instrument_detail", args=[self.instruments[0].pk]))
        self.assertEqual(response.context["style"], "candles")
        self.assertContains(response, '"type":"candlestick"')
        self.assertContains(response, "plotly-locale-pl.js")
        self.assertContains(response, '"locale": "pl"')

    def test_detail_line_style_and_unknown_style_fallback(self):
        """Widok liniowy nie zawiera świec, a nieznany rodzaj wykresu daje świece."""
        url = reverse("dashboard:instrument_detail", args=[self.instruments[0].pk])
        self.assertNotContains(self.client.get(url, {"chart": "line"}), '"type":"candlestick"')
        self.assertEqual(self.client.get(url, {"chart": "pie"}).context["style"], "candles")


class ChartFormatTests(SimpleTestCase):
    def test_price_decimals_follow_price_level(self):
        """Tanie instrumenty dostają więcej miejsc po przecinku, żeby cena nie wyglądała na zero."""
        self.assertEqual(charts.price_format(pd.Series([350.0, 360.0])), ",.2f")
        self.assertEqual(charts.price_format(pd.Series([0.5, 0.6])), ",.4f")
        self.assertEqual(charts.price_format(pd.Series([0.00002, 0.00003])), ",.8f")

    def test_volume_unit_matches_magnitude(self):
        """Jednostka wolumenu zależy od największej wartości w okresie."""
        self.assertEqual(charts.volume_unit(pd.Series([2.5e8, 1e7])), (1e6, "mln"))
        self.assertEqual(charts.volume_unit(pd.Series([19_000.0])), (1e3, "tys."))
        self.assertEqual(charts.volume_unit(pd.Series([12.5])), (1.0, ""))

    def test_price_filter_uses_polish_format(self):
        """Filtr ceny stosuje przecinek dziesiętny i separator tysięcy."""
        self.assertEqual(market_format.price(58793.93), "58\xa0793,93")
        self.assertEqual(market_format.price(0.00002345), "0,00002345")


@mock.patch("dashboard.views.run_collector")
class InstrumentManagementTests(TestCase):
    def setUp(self):
        self.instrument = Instrument.objects.create(
            symbol="AAA", name="AAA", instrument_type=Instrument.Type.STOCK, currency="USD"
        )

    def test_add_runs_collector_add_then_fetch(self, run):
        """Dodanie instrumentu uruchamia collector: najpierw dodanie, potem pobranie historii."""
        run.return_value = RunResult(ok=True, messages=[("INFO", "Dodano CDR.WA")])
        response = self.client.post(reverse("dashboard:instrument_add"), {"symbol": " cdr.wa ", "instrument_type": "stock"})
        self.assertRedirects(response, reverse("dashboard:instrument_list"))
        self.assertEqual(
            run.call_args_list,
            [
                mock.call("add", "CDR.WA", "--type", "stock"),
                mock.call("fetch", "--symbol", "CDR.WA", "--trigger", "web"),
            ],
        )

    def test_failed_add_skips_fetch_and_shows_error(self, run):
        """Gdy collector nie doda instrumentu, historia nie jest pobierana, a błąd trafia do komunikatów."""
        run.return_value = RunResult(ok=False, messages=[("ERROR", "HTTP 404")])
        response = self.client.post(
            reverse("dashboard:instrument_add"), {"symbol": "NOPE", "instrument_type": "stock"}, follow=True
        )
        self.assertEqual(run.call_count, 1)
        self.assertContains(response, "HTTP 404")

    def test_invalid_symbol_is_rejected_without_running_collector(self, run):
        """Symbol ze znakami spoza dozwolonego zestawu nie dociera do collectora."""
        response = self.client.post(
            reverse("dashboard:instrument_add"), {"symbol": "AA;del", "instrument_type": "stock"}, follow=True
        )
        run.assert_not_called()
        self.assertContains(response, "Dozwolone są litery")

    def test_toggle_hides_instrument(self, run):
        """Ukrycie instrumentu oznacza go jako nieaktywny."""
        self.client.post(reverse("dashboard:instrument_toggle", args=[self.instrument.pk]))
        self.instrument.refresh_from_db()
        self.assertFalse(self.instrument.is_active)

    def test_delete_removes_instrument_with_quotes(self, run):
        """Usunięcie instrumentu usuwa też jego notowania."""
        Quote.objects.create(
            instrument=self.instrument, trade_date=datetime.date(2026, 11, 24), open=1, high=1, low=1, close=1,
            volume=1, source="test",
        )
        self.client.post(reverse("dashboard:instrument_delete", args=[self.instrument.pk]))
        self.assertFalse(Instrument.objects.exists())
        self.assertFalse(Quote.objects.exists())

    def test_delete_requires_post(self, run):
        """Wejście na adres usuwania zwykłym linkiem niczego nie usuwa."""
        response = self.client.get(reverse("dashboard:instrument_delete", args=[self.instrument.pk]))
        self.assertEqual(response.status_code, 405)
        self.assertTrue(Instrument.objects.exists())

    def test_fetch_single_symbol_returns_to_page(self, run):
        """Pobranie danych jednego instrumentu wraca na stronę, z której wysłano formularz."""
        run.return_value = RunResult(ok=True, messages=[])
        detail = reverse("dashboard:instrument_detail", args=[self.instrument.pk])
        response = self.client.post(reverse("dashboard:fetch_quotes"), {"symbol": "AAA", "next": detail})
        run.assert_called_once_with("fetch", "--trigger", "web", "--symbol", "AAA")
        self.assertRedirects(response, detail)

    def test_fetch_ignores_external_redirect(self, run):
        """Adres powrotu spoza aplikacji jest ignorowany."""
        run.return_value = RunResult(ok=True, messages=[])
        response = self.client.post(reverse("dashboard:fetch_quotes"), {"next": "https://example.com/"})
        self.assertRedirects(response, reverse("dashboard:index"), fetch_redirect_response=False)


class CollectorRunnerTests(SimpleTestCase):
    def test_summary_replaces_per_instrument_info(self):
        """Przy podsumowaniu pobierania komunikaty INFO o instrumentach są pomijane, ostrzeżenia i błędy zostają."""
        output = (
            "2026-11-25 12:00:00,1 INFO collector: AAPL 1d: od 2026-11-24 zapisano notowań: 1\n"
            "2026-11-25 12:00:00,2 ERROR collector: MSFT 1d: HTTP 500\n"
            "2026-11-25 12:00:00,3 INFO collector.summary: Pobrano notowania instrumentów: 1 z 2\n"
            "2026-11-25 12:00:00,4 WARNING collector: Alert AAPL: cena co najmniej 1 USD (obecnie 2 USD)\n"
        )
        self.assertEqual(parse_log(output), [
            ("ERROR", "MSFT 1d: HTTP 500"), ("INFO", "Pobrano notowania instrumentów: 1 z 2"),
            ("WARNING", "Alert AAPL: cena co najmniej 1 USD (obecnie 2 USD)"),
        ])

    def test_log_lines_are_parsed_with_level(self):
        """Z wyjścia collectora brane są tylko linie logu, razem z poziomem."""
        output = (
            "2026-11-25 12:00:00,123 INFO collector: AAPL: od 2026-11-24 zapisano notowań: 1\n"
            "Traceback (most recent call last):\n"
            "2026-11-25 12:00:01,456 ERROR collector: HTTP 404 z https://example\n"
        )
        self.assertEqual(
            parse_log(output),
            [("INFO", "AAPL: od 2026-11-24 zapisano notowań: 1"), ("ERROR", "HTTP 404 z https://example")],
        )


class FetchStatusTests(TestCase):
    def setUp(self):
        patcher = mock.patch("dashboard.views.schedule_enabled", return_value=True)
        self.schedule_enabled = patcher.start()
        self.addCleanup(patcher.stop)

    def test_disabled_schedule_shows_no_overdue_warning(self):
        """Celowo wyłączony harmonogram nie daje ostrzeżenia o braku pobrań."""
        self.run_at(hours_ago=50)
        self.schedule_enabled.return_value = False
        self.assertFalse(self.client.get(reverse("dashboard:index")).context["schedule_overdue"])

    def run_at(self, hours_ago, trigger=FetchRun.Trigger.SCHEDULE, **fields):
        run = FetchRun.objects.create(trigger=trigger, **fields)
        started = timezone.now() - datetime.timedelta(hours=hours_ago)
        FetchRun.objects.filter(pk=run.pk).update(started_at=started, finished_at=started)
        return run

    def test_overview_shows_last_run(self):
        """Przegląd pokazuje źródło i wynik ostatniego pobrania."""
        self.run_at(2, status=FetchRun.Status.OK, instruments_ok=6)
        response = self.client.get(reverse("dashboard:index"))
        self.assertContains(response, "Ostatnie pobranie")
        self.assertContains(response, "harmonogram")
        self.assertContains(response, "✓ sukces")

    def test_overdue_schedule_shows_warning(self):
        """Gdy harmonogram nie działał ponad dobę, strona ostrzega, nawet jeśli później pobierano ręcznie."""
        self.run_at(30, status=FetchRun.Status.OK)
        self.run_at(1, trigger=FetchRun.Trigger.WEB, status=FetchRun.Status.OK)
        response = self.client.get(reverse("dashboard:index"))
        self.assertTrue(response.context["schedule_overdue"])
        self.assertContains(response, "Harmonogram nie pobierał danych")

    def test_missing_schedule_shows_install_hint(self):
        """Bez żadnego przebiegu z harmonogramu strona podpowiada, jak go zainstalować."""
        response = self.client.get(reverse("dashboard:instrument_list"))
        self.assertContains(response, "schedule.ps1 install")

    def test_history_lists_runs_with_errors(self):
        """Historia pobrań pokazuje wynik częściowy i treść błędów."""
        self.run_at(1, status=FetchRun.Status.PARTIAL, instruments_ok=5, instruments_failed=1, errors="PKO.WA: HTTP 500")
        response = self.client.get(reverse("dashboard:instrument_list"))
        self.assertContains(response, "Historia pobrań")
        self.assertContains(response, "! częściowy")
        self.assertContains(response, "PKO.WA: HTTP 500")

    def test_unfinished_old_run_is_shown_as_interrupted(self):
        """Przebieg bez zakończenia starszy niż limit jest oznaczany jako przerwany."""
        run = FetchRun.objects.create(trigger=FetchRun.Trigger.SCHEDULE)
        FetchRun.objects.filter(pk=run.pk).update(started_at=timezone.now() - datetime.timedelta(hours=2))
        response = self.client.get(reverse("dashboard:instrument_list"))
        self.assertContains(response, "✕ przerwane")


class ExportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        today = timezone.localdate()
        cls.instrument = Instrument.objects.create(
            symbol="CDR.WA", name="CD Projekt", instrument_type=Instrument.Type.STOCK, currency="PLN"
        )
        Quote.objects.bulk_create(
            Quote(
                instrument=cls.instrument, trade_date=today - datetime.timedelta(days=d), open=Decimal("100.5"),
                high=Decimal("1105.25"), low=Decimal("95"), close=Decimal(100 + d) + Decimal("0.25"),
                volume=Decimal(1000), source="test",
            )
            for d in range(100)
        )

    def download(self, name, *args, **params):
        response = self.client.get(reverse(f"dashboard:{name}", args=args), params)
        self.assertEqual(response.status_code, 200)
        return response, response.content.decode("utf-8")

    def test_excel_quotes_use_semicolon_decimal_comma_and_bom(self):
        """Wariant dla Excela ma średnik, przecinek dziesiętny i znacznik BOM, a okres zgadza się z wyborem."""
        response, text = self.download("export_quotes", self.instrument.pk, days=30)
        self.assertTrue(text.startswith("﻿"))
        lines = text.lstrip("﻿").splitlines()
        self.assertEqual(
            lines[0],
            "data;otwarcie;maksimum;minimum;zamkniecie;wolumen;stopa_zwrotu_proc;sma_20;sma_50;"
            "bollinger_gorna;bollinger_dolna;rsi_14;macd;macd_sygnal;macd_histogram",
        )
        self.assertIn(";100,5;1105,25;95,0;", lines[1])
        self.assertEqual(len(lines) - 1, 31)
        self.assertRegex(response["Content-Disposition"], r'attachment; filename="CDR\.WA_\d{4}-\d{2}-\d{2}_\d{4}-\d{2}-\d{2}\.csv"')

    def test_standard_quotes_use_comma_and_dot(self):
        """Wariant standardowy ma przecinek jako separator, kropkę dziesiętną i nie ma znacznika BOM."""
        _, text = self.download("export_quotes", self.instrument.pk, days=30, format="standard")
        self.assertFalse(text.startswith("﻿"))
        self.assertIn(",100.5,1105.25,95.0,", text.splitlines()[1])

    def test_summary_export_has_one_row_per_selected_instrument(self):
        """Eksport statystyk zawiera instrumenty z przeglądu z polskimi znakami zachowanymi w nazwie typu."""
        _, text = self.download("export_summary", days=90)
        header, row = text.lstrip("﻿").splitlines()
        self.assertTrue(header.startswith("symbol;nazwa;typ;waluta;"))
        self.assertTrue(row.startswith("CDR.WA;CD Projekt;akcja;PLN;"))

    def test_export_without_quotes_returns_404(self):
        """Eksport instrumentu bez notowań w okresie daje 404 zamiast pustego pliku."""
        Quote.objects.all().delete()
        response = self.client.get(reverse("dashboard:export_quotes", args=[self.instrument.pk]))
        self.assertEqual(response.status_code, 404)

    def test_pages_link_to_exports(self):
        """Przegląd i strona instrumentu zawierają linki do obu wariantów CSV."""
        detail = self.client.get(reverse("dashboard:instrument_detail", args=[self.instrument.pk]), {"days": 90})
        self.assertContains(detail, "export.csv?days=90&amp;format=excel")
        self.assertContains(self.client.get(reverse("dashboard:index")), "statystyki.csv?days=180&amp;format=standard")


def wilder_rsi_reference(closes, period=14):
    """Klasyczny RSI Wildera liczony pętlą: start od średniej z pierwszych `period` zmian, potem wygładzanie."""
    deltas = [b - a for a, b in zip(closes, closes[1:])]
    gains = [max(d, 0) for d in deltas]
    losses = [max(-d, 0) for d in deltas]
    avg_gain, avg_loss = sum(gains[:period]) / period, sum(losses[:period]) / period
    for gain, loss in zip(gains[period:], losses[period:]):
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
    return 100 - 100 / (1 + avg_gain / avg_loss)


class IndicatorTests(SimpleTestCase):
    def test_rsi_matches_classic_wilder_after_warmup(self):
        """Po rozbiegu RSI zgadza się z klasyczną definicją Wildera z dokładnością do setnych."""
        import math
        closes = [100 + 10 * math.sin(i / 5) + i * 0.1 for i in range(200)]
        result = analysis.rsi(pd.Series(closes))
        self.assertAlmostEqual(result.iloc[-1], wilder_rsi_reference(closes), places=2)

    def test_rsi_extremes(self):
        """Same wzrosty dają RSI 100, same spadki 0, a pierwsze 14 notowań nie ma wartości."""
        rising = analysis.rsi(pd.Series(range(1, 40), dtype=float))
        falling = analysis.rsi(pd.Series(range(40, 1, -1), dtype=float))
        self.assertTrue(rising.iloc[:14].isna().all())
        self.assertEqual(rising.iloc[-1], 100.0)
        self.assertEqual(falling.iloc[-1], 0.0)

    def test_bollinger_bands_use_population_std(self):
        """Wstęgi to średnia z 20 dni plus/minus dwa odchylenia standardowe populacji."""
        upper, lower = analysis.bollinger_bands(pd.Series(range(1, 21), dtype=float))
        spread = 2 * (399 / 12) ** 0.5
        self.assertAlmostEqual(upper.iloc[-1], 10.5 + spread)
        self.assertAlmostEqual(lower.iloc[-1], 10.5 - spread)
        self.assertTrue(upper.iloc[:19].isna().all())

    def test_rsi_of_constant_price_is_neutral(self):
        """Brak jakichkolwiek zmian ceny daje RSI 50 (strefa neutralna), a nie 100."""
        self.assertEqual(analysis.rsi(pd.Series([10.0] * 30)).iloc[-1], 50.0)

    def test_rsi_zone(self):
        """Strefa RSI: od 70 wykupienie, do 30 wyprzedanie, pomiędzy neutralna."""
        base = analysis.summarize(frame([100.0, 101.0]), 252)
        zones = [analysis.Summary(**{**base.__dict__, "rsi": value}).rsi_zone for value in (75, 50, 25, None)]
        self.assertEqual(zones, ["wykupienie", "neutralna", "wyprzedanie", None])


class IndicatorViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        today = timezone.localdate()
        cls.instrument = Instrument.objects.create(
            symbol="AAA", name="AAA", instrument_type=Instrument.Type.STOCK, currency="USD"
        )
        Quote.objects.bulk_create(
            Quote(
                instrument=cls.instrument, trade_date=today - datetime.timedelta(days=d), open=Decimal(100),
                high=Decimal(130), low=Decimal(90), close=Decimal(100 + (d % 7)), volume=Decimal(1000),
                source="test",
            )
            for d in range(200)
        )

    def detail(self, **params):
        return self.client.get(reverse("dashboard:instrument_detail", args=[self.instrument.pk]), params)

    def test_detail_shows_rsi_and_bands_by_default(self):
        """Strona instrumentu domyślnie pokazuje wstęgi Bollingera, wykres RSI i kafelek RSI."""
        response = self.detail()
        self.assertContains(response, '"legendgroup":"bollinger"')
        self.assertContains(response, "<h2>RSI 14</h2>", html=True)
        self.assertIsNotNone(response.context["summary"].rsi)

    def test_bands_can_be_hidden_and_settings_survive_period_change(self):
        """Wyłączenie wstęg je ukrywa, a linki okresu zachowują rodzaj wykresu i ustawienie wstęg."""
        response = self.detail(bb="0", chart="line", days=90)
        self.assertNotContains(response, '"legendgroup":"bollinger"')
        self.assertContains(response, "?days=30&amp;chart=line&amp;bb=0")
        self.assertEqual(response.context["bands_toggle_url"], "?days=90&chart=line&bb=1&vs=none")

    def test_overview_shows_rsi_column(self):
        """Przegląd ma kolumnę RSI 14."""
        self.assertContains(self.client.get(reverse("dashboard:index")), "<th>RSI 14</th>", html=True)


class MacdAndBenchmarkTests(SimpleTestCase):
    def test_macd_of_constant_price_is_zero(self):
        """Przy stałej cenie obie średnie są równe, więc MACD, sygnał i histogram wynoszą zero."""
        line, signal, hist = analysis.macd(pd.Series([50.0] * 60))
        self.assertAlmostEqual(line.iloc[-1], 0)
        self.assertAlmostEqual(signal.iloc[-1], 0)
        self.assertAlmostEqual(hist.iloc[-1], 0)

    def test_macd_of_linear_trend_converges_to_ema_lag_difference(self):
        """Przy liniowym wzroście MACD dąży do różnicy opóźnień średnich: (26 - 12) / 2 = 7 przyrostów dziennych."""
        line, signal, hist = analysis.macd(pd.Series([float(i) for i in range(400)]))
        self.assertAlmostEqual(line.iloc[-1], 7.0, places=4)
        self.assertAlmostEqual(hist.iloc[-1], 0.0, places=4)
        self.assertTrue(line.iloc[:25].isna().all())

    def test_benchmark_beta_of_doubled_returns_is_two(self):
        """Instrument o podwojonych dziennych zwrotach ma betę 2 i korelację 1 względem punktu odniesienia."""
        bench_returns = [0.01, -0.02, 0.015, 0.005, -0.01, 0.02, -0.005]
        bench, inst = [100.0], [100.0]
        for r in bench_returns:
            bench.append(bench[-1] * (1 + r))
            inst.append(inst[-1] * (1 + 2 * r))
        index = pd.date_range("2026-01-01", periods=len(bench), freq="D")
        result = analysis.compare_with_benchmark(pd.Series(inst, index=index), pd.Series(bench, index=index))
        self.assertAlmostEqual(result.beta, 2.0)
        self.assertAlmostEqual(result.correlation, 1.0)
        self.assertEqual(list(result.normalized.iloc[0]), [100.0, 100.0])

    def test_benchmark_uses_only_common_days(self):
        """Porównanie liczy zwroty tylko z dni wspólnych, a bez wspólnych notowań zwraca None."""
        crypto = frame([100.0, 200.0, 110.0, 121.0])["close"]
        stock = crypto.drop(crypto.index[1]) / 10
        result = analysis.compare_with_benchmark(crypto, stock)
        self.assertEqual(result.days, 3)
        self.assertAlmostEqual(result.return_pct, 21.0)
        self.assertAlmostEqual(result.excess_pct, 0.0)
        self.assertIsNone(analysis.compare_with_benchmark(crypto.iloc[:1], stock))

    def test_default_benchmark_rules(self):
        """Domyślnie: dla akcji indeks w tej samej walucie, dla kryptowaluty BTC, dla indeksu brak."""
        def make(pk, symbol, kind, currency="USD"):
            return Instrument(pk=pk, symbol=symbol, name=symbol, instrument_type=kind, currency=currency)

        spx = make(1, "^GSPC", Instrument.Type.INDEX)
        wig = make(2, "ETFBW20TR.WA", Instrument.Type.INDEX, "PLN")
        btc = make(3, "BTCUSDT", Instrument.Type.CRYPTO, "USDT")
        candidates = [spx, wig, btc]
        self.assertEqual(analysis.default_benchmark(make(4, "CDR.WA", "stock", "PLN"), candidates), wig)
        self.assertEqual(analysis.default_benchmark(make(5, "AAPL", "stock"), candidates), spx)
        self.assertEqual(analysis.default_benchmark(make(6, "ETHUSDT", "crypto", "USDT"), candidates), btc)
        self.assertIsNone(analysis.default_benchmark(btc, candidates))
        self.assertIsNone(analysis.default_benchmark(spx, candidates))


class BenchmarkViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        today = timezone.localdate()
        cls.stock = Instrument.objects.create(symbol="AAA", name="AAA", instrument_type="stock", currency="USD")
        cls.index = Instrument.objects.create(symbol="^IDX", name="Indeks", instrument_type="index", currency="USD")
        for instrument, base in ((cls.stock, 100), (cls.index, 1000)):
            Quote.objects.bulk_create(
                Quote(
                    instrument=instrument, trade_date=today - datetime.timedelta(days=d), open=Decimal(base),
                    high=Decimal(base * 2), low=Decimal(base // 2), close=Decimal(base + (d % 5)),
                    volume=Decimal(10), source="test",
                )
                for d in range(120)
            )

    def detail(self, **params):
        return self.client.get(reverse("dashboard:instrument_detail", args=[self.stock.pk]), params)

    def test_default_benchmark_comparison_and_macd_are_shown(self):
        """Strona akcji porównuje ją domyślnie z indeksem w tej samej walucie i pokazuje MACD."""
        response = self.detail(days=90)
        self.assertEqual(response.context["benchmark"], self.index)
        self.assertIsNotNone(response.context["comparison"].beta)
        self.assertContains(response, "Zmiana ^IDX")
        self.assertContains(response, "<h2>MACD (12, 26, 9)</h2>", html=True)

    def test_benchmark_can_be_turned_off_and_choice_survives_period_change(self):
        """Wybór braku porównania wyłącza je, a linki okresu zachowują ten wybór."""
        response = self.detail(vs="none", days=90)
        self.assertIsNone(response.context["benchmark"])
        self.assertNotIn("comparison", response.context)
        self.assertContains(response, "vs=none")


class HourlyAnalysisTests(SimpleTestCase):
    def test_hourly_axis_skips_gaps_longer_than_one_candle(self):
        """Oś godzinowa pomija przerwę nocną od końca ostatniej świecy do pierwszej świecy kolejnej sesji."""
        times = ["2026-11-24 09:00", "2026-11-24 10:00", "2026-11-24 11:00", "2026-11-25 09:00"]
        index = pd.DatetimeIndex(times).tz_localize("Europe/Warsaw")
        axis = charts.TimeAxis.hourly(index)
        self.assertEqual(axis.rangebreaks, ({"bounds": ["2026-11-24T12:00:00", "2026-11-25T09:00:00"]},))
        self.assertEqual(axis.hoverformat, charts.HOVER_TIME)

    def test_bars_per_year_scales_by_candles_per_session(self):
        """Akcja z 7 świecami na sesję ma 7 × 252 świec w roku, a notowania dzienne po prostu 252."""
        index = pd.DatetimeIndex([f"2026-11-{day} {hour}:30" for day in (23, 24, 25) for hour in range(9, 16)])
        hourly = pd.DataFrame({"close": 1.0}, index=index)
        self.assertEqual(analysis.bars_per_year(hourly, Instrument.Type.STOCK), 7 * 252)
        self.assertEqual(analysis.bars_per_year(frame([1.0, 2.0]), Instrument.Type.STOCK), 252)


class HourlyViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        last_hour = timezone.now().replace(minute=0, second=0, microsecond=0)
        cls.crypto = Instrument.objects.create(
            symbol="BTCUSDT", name="BTC/USDT", instrument_type=Instrument.Type.CRYPTO, currency="USDT"
        )
        cls.stock = Instrument.objects.create(symbol="AAA", name="AAA", instrument_type="stock", currency="USD")
        IntradayQuote.objects.bulk_create(
            IntradayQuote(
                instrument=cls.crypto, timestamp=last_hour - datetime.timedelta(hours=h), open=Decimal(100),
                high=Decimal(120), low=Decimal(90), close=Decimal(100 + (h % 9)), volume=Decimal(5), source="test",
            )
            for h in range(400)
        )

    def detail(self, instrument, **params):
        return self.client.get(reverse("dashboard:instrument_detail", args=[instrument.pk]), params)

    def test_frame_has_local_time_and_indicators_from_first_candle(self):
        """Ramka godzinowa ma czas lokalny ze strefą, a rozbieg w świecach daje SMA 50 od pierwszej świecy okresu."""
        df = analysis.intraday_frame(self.crypto, timezone.now() - datetime.timedelta(days=7))
        self.assertEqual(str(df.index.tz), "Europe/Warsaw")
        self.assertEqual(len(df), 7 * 24)
        self.assertFalse(pd.isna(df["sma_50"].iloc[0]))

    def test_hourly_detail_shows_candles_and_keeps_interval_in_links(self):
        """Widok godzinowy pokazuje wykresy ze świecami godzinowymi, a linki okresów zachowują interwał."""
        response = self.detail(self.crypto, interval="1h", days=7)
        self.assertTrue(response.context["hourly"])
        self.assertIsNotNone(response.context["summary"].rsi)
        self.assertContains(response, "<h2>Wolumen godzinowy</h2>", html=True)
        self.assertContains(response, "z 14 godzin")
        self.assertContains(response, "?days=30&amp;interval=1h&amp;chart=candles")
        self.assertEqual(response.context["interval_urls"]["1d"], "?days=180&chart=candles&bb=1&vs=none")

    def test_hourly_period_beyond_yahoo_limit_is_not_accepted(self):
        """Okres godzinowy dłuższy niż 730 dni (limit historii Yahoo) daje okres domyślny."""
        self.assertEqual(self.detail(self.crypto, interval="1h", days=731).context["days"], 14)

    def test_hourly_detail_without_candles_shows_hint(self):
        """Instrument bez świec godzinowych pokazuje polecenie collectora z interwałem 1h."""
        self.assertContains(self.detail(self.stock, interval="1h"), "--interval 1h")

    def test_hourly_export_has_time_column(self):
        """Eksport godzinowy ma kolumnę czasu z godziną i interwał w nazwie pliku."""
        url = reverse("dashboard:export_quotes", args=[self.crypto.pk])
        response = self.client.get(url, {"interval": "1h", "days": 7})
        header, first = response.content.decode("utf-8").lstrip("\ufeff").splitlines()[:2]
        self.assertTrue(header.startswith("czas;czas_utc;otwarcie;"))
        self.assertRegex(first, r"^\d{4}-\d{2}-\d{2} \d{2}:00;\d{4}-\d{2}-\d{2} \d{2}:00;")
        self.assertIn("BTCUSDT_1h_", response["Content-Disposition"])

    def test_instrument_list_shows_hourly_count(self):
        """Lista instrumentów pokazuje liczbę świec godzinowych obok notowań dziennych."""
        response = self.client.get(reverse("dashboard:instrument_list"))
        crypto = next(i for i in response.context["instruments"] if i.pk == self.crypto.pk)
        self.assertEqual((crypto.count, crypto.hourly_count), (0, 400))


class AlertViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.instrument = Instrument.objects.create(symbol="AAA", name="AAA", instrument_type="stock", currency="USD")
        Quote.objects.create(
            instrument=cls.instrument, trade_date=timezone.localdate(), open=Decimal(10), high=Decimal(12),
            low=Decimal(9), close=Decimal(11), volume=Decimal(1), source="test",
        )

    def test_alert_is_added_and_listed_with_current_price(self):
        """Dodany alert pojawia się na liście z warunkiem i bieżącą ceną."""
        response = self.client.post(
            reverse("dashboard:alert_add"),
            {"instrument": self.instrument.pk, "condition": "price_above", "threshold": "12.5"},
            follow=True,
        )
        self.assertContains(response, "cena co najmniej 12,5 USD")
        self.assertEqual(response.context["alerts"][0].current, Decimal(11))

    def test_instrument_page_adds_alert_and_purchase_and_returns(self):
        """Okienka na stronie instrumentu mają ten instrument z ceną, a po dodaniu wracamy na tę stronę."""
        page = reverse("dashboard:instrument_detail", args=[self.instrument.pk]) + "?interval=1h&days=14"
        response = self.client.get(page)
        self.assertContains(response, 'id="position-dialog"')
        self.assertContains(response, 'id="alert-dialog"')
        self.assertEqual(response.context["position_form"].initial["price"], "11")
        alert = self.client.post(reverse("dashboard:alert_add"), {
            "instrument": self.instrument.pk, "condition": "price_above", "threshold": "12", "next": page,
        })
        purchase = self.client.post(reverse("dashboard:position_add"), {
            "instrument": self.instrument.pk, "quantity": "2", "price": "11",
            "bought_on": timezone.localdate().isoformat(), "next": page,
        })
        self.assertRedirects(alert, page, fetch_redirect_response=False)
        self.assertRedirects(purchase, page, fetch_redirect_response=False)
        self.assertEqual((Alert.objects.count(), Position.objects.count()), (1, 1))

    def test_foreign_next_is_ignored(self):
        """Adres powrotu spoza aplikacji jest pomijany i dodanie wraca na listę alertów."""
        response = self.client.post(reverse("dashboard:alert_add"), {
            "instrument": self.instrument.pk, "condition": "price_above", "threshold": "12",
            "next": "https://example.com/",
        })
        self.assertRedirects(response, reverse("dashboard:alert_list"), fetch_redirect_response=False)

    def test_non_positive_threshold_is_rejected(self):
        """Próg zero albo ujemny jest odrzucany z komunikatem."""
        response = self.client.post(
            reverse("dashboard:alert_add"),
            {"instrument": self.instrument.pk, "condition": "fall", "threshold": "-5"},
            follow=True,
        )
        self.assertContains(response, "Próg musi być większy od zera")
        self.assertFalse(Alert.objects.exists())

    def test_triggered_alert_shows_badge_and_can_be_rearmed(self):
        """Wyzwolony alert daje licznik w nawigacji, a ponowne uzbrojenie go zeruje."""
        alert = Alert.objects.create(instrument=self.instrument, condition="price_below", threshold=20)
        alert.trigger(Decimal(11))
        self.assertContains(self.client.get(reverse("dashboard:index")), 'title="Wyzwolone alerty">1</span>')
        self.client.post(reverse("dashboard:alert_rearm", args=[alert.pk]))
        alert.refresh_from_db()
        self.assertFalse(alert.is_triggered)
        self.assertNotContains(self.client.get(reverse("dashboard:index")), 'title="Wyzwolone alerty"')

    def test_instrument_page_links_to_prefilled_alert_form(self):
        """Link „Dodaj alert” ze strony instrumentu otwiera formularz z wybranym instrumentem."""
        detail = self.client.get(reverse("dashboard:instrument_detail", args=[self.instrument.pk]))
        self.assertContains(detail, f"/alerts/?instrument={self.instrument.pk}")
        form = self.client.get(reverse("dashboard:alert_list"), {"instrument": self.instrument.pk}).context["form"]
        self.assertEqual(str(form["instrument"].value()), str(self.instrument.pk))


class PortfolioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.aaa = Instrument.objects.create(symbol="AAA", name="AAA", instrument_type="stock", currency="USD")
        cls.cdr = Instrument.objects.create(symbol="CDR.WA", name="CDR", instrument_type="stock", currency="PLN")
        # Piątek 2026-11-20 i poniedziałek 2026-11-23: zakup w sobotę ma cenę z piątku.
        for day, close in ((20, 100), (23, 110), (24, 120)):
            Quote.objects.create(
                instrument=cls.aaa, trade_date=datetime.date(2026, 11, day), open=Decimal(close),
                high=Decimal(close), low=Decimal(close), close=Decimal(close), volume=Decimal(1), source="test",
            )

    def buy(self, instrument, quantity, price, day):
        return Position.objects.create(
            instrument=instrument, quantity=Decimal(quantity), price=Decimal(price),
            bought_on=datetime.date(2026, 11, day),
        )

    def parts(self):
        return analysis.portfolio(list(Position.objects.select_related("instrument")))

    def test_history_values_positions_from_purchase_day(self):
        """Wartość liczona jest od dnia zakupu z ostatnią ceną (także w dzień bez sesji), a koszt rośnie skokowo."""
        self.buy(self.aaa, "2", "90", 20)
        self.buy(self.aaa, "1", "105", 21)
        history = self.parts()[0].history
        self.assertEqual(
            [d.strftime("%d") for d in history.index], ["20", "21", "23", "24"]
        )
        self.assertEqual(list(history["value"]), [200.0, 300.0, 330.0, 360.0])
        self.assertEqual(list(history["cost"]), [180.0, 285.0, 285.0, 285.0])

    def test_holdings_are_summed_per_instrument_and_split_by_currency(self):
        """Zakupy instrumentu sumują się w jedną pozycję, a każda waluta ma osobną część z własnym wynikiem."""
        self.buy(self.aaa, "2", "90", 20)
        self.buy(self.aaa, "1", "105", 21)
        self.buy(self.cdr, "10", "50", 24)
        usd, pln = sorted(self.parts(), key=lambda part: part.currency, reverse=True)
        (holding,) = usd.holdings
        self.assertEqual((holding.quantity, holding.cost, holding.price), (3.0, 285.0, 120.0))
        self.assertAlmostEqual(holding.avg_price, 95.0)
        self.assertAlmostEqual(usd.pnl_pct, 75 / 285 * 100)
        # Instrument bez notowań wyceniany jest po koszcie zakupu, także w historii.
        self.assertEqual((pln.value, pln.pnl), (500.0, 0.0))
        self.assertEqual(list(pln.history["value"]), [500.0])

    def test_page_shows_parts_chart_and_purchases(self):
        """Strona portfela pokazuje część w każdej walucie z wykresem oraz listę zakupów."""
        self.buy(self.aaa, "0.5", "90", 20)
        response = self.client.get(reverse("dashboard:portfolio"))
        self.assertContains(response, "<h2>Część w USD</h2>", html=True)
        self.assertContains(response, '"name":"Koszt zakupu"')
        self.assertContains(response, "<td>0,5</td>", html=True)

    def test_instrument_page_links_to_prefilled_purchase(self):
        """Link „Dodaj do portfela” ze strony instrumentu wybiera instrument i podpowiada ostatnią cenę."""
        detail = self.client.get(reverse("dashboard:instrument_detail", args=[self.aaa.pk]))
        self.assertContains(detail, f"/portfolio/?instrument={self.aaa.pk}")
        form = self.client.get(reverse("dashboard:portfolio"), {"instrument": self.aaa.pk}).context["form"]
        self.assertEqual((form["instrument"].value(), form["price"].value()), (self.aaa.pk, "120"))
        invalid = self.client.get(reverse("dashboard:portfolio"), {"instrument": "x"}).context["form"]
        self.assertIsNone(invalid["price"].value())

    def test_price_hint_uses_close_of_purchase_day(self):
        """Podpowiedź ceny to zamknięcie z dnia zakupu, a w dzień bez sesji z ostatniego wcześniejszego notowania."""
        url = reverse("dashboard:position_price")
        same_day = self.client.get(url, {"instrument": self.aaa.pk, "date": "2026-11-23"}).json()
        self.assertEqual(same_day, {"price": "110", "note": "Cena zamknięcia z 2026-11-23: 110 USD."})
        weekend = self.client.get(url, {"instrument": self.aaa.pk, "date": "2026-11-22"}).json()
        self.assertEqual(weekend["price"], "100")
        self.assertIn("ostatnie notowanie przed wybranym dniem", weekend["note"])
        self.assertEqual(self.client.get(url, {"instrument": self.aaa.pk, "date": "2026-12-31"}).json()["price"], "120")

    def test_price_hint_without_quotes_or_with_bad_input(self):
        """Bez notowań do danego dnia cena jest pusta z wyjaśnieniem; zły instrument albo data dają 400."""
        url = reverse("dashboard:position_price")
        before = self.client.get(url, {"instrument": self.aaa.pk, "date": "2026-11-19"}).json()
        self.assertEqual(before["price"], None)
        self.assertIn("wpisz cenę", before["note"])
        for params in ({"instrument": "x", "date": "2026-11-23"}, {"instrument": self.aaa.pk, "date": "2026-13-45"},
                       {"instrument": self.aaa.pk, "date": "wczoraj"}, {"instrument": 999999, "date": "2026-11-23"}):
            self.assertEqual(self.client.get(url, params).status_code, 400, params)

    def test_price_hint_prefers_hourly_candle_of_running_session(self):
        """W dniu, w którym są świece godzinowe nowsze od notowania dziennego, podpowiedzią jest ostatnia świeca."""
        moment = timezone.make_aware(datetime.datetime(2026, 11, 25, 15, 0))
        IntradayQuote.objects.create(
            instrument=self.aaa, timestamp=moment, open=Decimal(125), high=Decimal(126), low=Decimal(125),
            close=Decimal("125.5"), volume=Decimal(1), source="test",
        )
        url = reverse("dashboard:position_price")
        data = self.client.get(url, {"instrument": self.aaa.pk, "date": "2026-11-25"}).json()
        self.assertEqual(data, {"price": "125.5", "note": "Ostatnia cena z 2026-11-25 15:00: 125,5 USD."})
        self.assertEqual(self.client.get(url, {"instrument": self.aaa.pk, "date": "2026-11-24"}).json()["price"], "120")

    def test_purchase_from_the_future_is_rejected(self):
        """Zakup z datą z przyszłości albo z ilością zero jest odrzucany z komunikatem."""
        response = self.client.post(reverse("dashboard:position_add"), {
            "instrument": self.aaa.pk, "quantity": "0", "price": "10",
            "bought_on": (timezone.localdate() + datetime.timedelta(days=1)).isoformat(),
        }, follow=True)
        self.assertContains(response, "Data zakupu nie może być z przyszłości.")
        self.assertContains(response, "Ilość musi być większa od zera.")
        self.assertFalse(Position.objects.exists())

    def test_history_export(self):
        """Eksport historii części portfela zawiera wartość, koszt i wynik; nieznana waluta daje 404."""
        self.buy(self.aaa, "1", "100", 23)
        url = reverse("dashboard:export_portfolio")
        text = self.client.get(url, {"currency": "USD", "format": "standard"}).content.decode("utf-8")
        self.assertEqual(text.splitlines()[:2], ["data,wartosc,koszt_zakupu,wynik", "2026-11-23,110.0,100.0,10.0"])
        self.assertEqual(self.client.get(url, {"currency": "EUR"}).status_code, 404)


class ReviewFixTests(TestCase):
    def test_deleting_instrument_reports_positions_and_alerts(self):
        """Potwierdzenie i komunikat usunięcia instrumentu wymieniają kasowane pozycje portfela i alerty."""
        instrument = Instrument.objects.create(symbol="AAA", name="AAA", instrument_type="stock", currency="USD")
        Position.objects.create(instrument=instrument, quantity=1, price=10, bought_on=datetime.date(2026, 11, 2))
        Alert.objects.create(instrument=instrument, condition="price_above", threshold=20)
        listing = self.client.get(reverse("dashboard:instrument_list"))
        self.assertContains(listing, "pozycjami portfela (1) i alertami (1)")
        response = self.client.post(reverse("dashboard:instrument_delete", args=[instrument.pk]), follow=True)
        self.assertContains(response, "pozycje portfela: 1, alerty: 1")

    def test_ninth_instrument_gets_dashed_line_and_styles_stay_stable(self):
        """Dziewiąty instrument dostaje pierwszy kolor z linią kreskowaną; ukrycie nie zmienia stylów pozostałych,
        a zwolniony styl dostaje następny dodany instrument."""
        from .views import _instrument_colors

        def add(n):
            return Instrument.objects.create(symbol=f"S{n}", name=f"S{n}", instrument_type="stock", currency="USD")

        instruments = [add(n) for n in range(len(charts.SERIES_COLORS) + 1)]
        first, second, ninth = instruments[0], instruments[1], instruments[-1]
        styles = _instrument_colors()
        self.assertEqual(styles[ninth.pk], charts.SeriesStyle(charts.SERIES_COLORS[0], "dash"))
        self.assertEqual(styles[first.pk], charts.SeriesStyle(charts.SERIES_COLORS[0], "solid"))
        self.client.post(reverse("dashboard:instrument_toggle", args=[first.pk]))
        tenth = add(99)
        styles_after = _instrument_colors()
        self.assertEqual((styles_after[second.pk], styles_after[ninth.pk]), (styles[second.pk], styles[ninth.pk]))
        self.assertEqual(styles_after[tenth.pk], styles[first.pk])

    def test_overview_charts_every_instrument_beyond_palette(self):
        """Przegląd rysuje na wykresie także instrumenty ponad liczbę kolorów palety, z linią kreskowaną."""
        for n in range(len(charts.SERIES_COLORS) + 1):
            instrument = Instrument.objects.create(symbol=f"S{n}", name=f"S{n}", instrument_type="stock", currency="USD")
            for day in (1, 2):
                Quote.objects.create(
                    instrument=instrument, trade_date=timezone.localdate() - datetime.timedelta(days=day),
                    open=Decimal(10), high=Decimal(10), low=Decimal(10), close=Decimal(10), volume=Decimal(1),
                    source="test",
                )
        response = self.client.get(reverse("dashboard:index"))
        self.assertContains(response, '"name":"S8"')
        self.assertContains(response, '"dash":"dash"')
        self.assertContains(response, "border: 2px dashed #257de0")

    def test_timeout_finishes_running_fetch_run(self):
        """Przekroczenie limitu czasu przez collector kończy jego przebieg w historii jako błąd."""
        import subprocess

        from . import collector_runner

        def hang(*args, **kwargs):
            FetchRun.objects.create(trigger=FetchRun.Trigger.WEB)
            raise subprocess.TimeoutExpired("collector", 180)

        with mock.patch.object(collector_runner.subprocess, "run", side_effect=hang):
            result = collector_runner.run_collector("fetch")
        self.assertFalse(result.ok)
        run = FetchRun.objects.get()
        self.assertEqual(run.status, FetchRun.Status.ERROR)
        self.assertIn("nie zakończył pracy", run.errors)


class NamingAndSearchTests(TestCase):
    def test_short_name_drops_legal_form(self):
        """Krótka nazwa nie zawiera formy prawnej spółki."""
        from market.naming import short_name

        cases = {
            "Apple Inc.": "Apple", "Microsoft Corporation": "Microsoft", "CD Projekt Red S.A.": "CD Projekt Red",
            "Powszechna Kasa Oszczednosci Bank Polski Spólka Akcyjna": "Powszechna Kasa Oszczednosci Bank Polski",
            "S&P 500": "S&P 500",
        }
        for name, expected in cases.items():
            self.assertEqual(short_name(name), expected)

    def test_label_and_rename(self):
        """Instrument wyświetla się krótką nazwą; pusta nazwa przywraca symbol."""
        instrument = Instrument.objects.create(
            symbol="CDR.WA", name="CD Projekt Red S.A.", display_name="CD Projekt Red", instrument_type="stock",
            currency="PLN",
        )
        self.assertContains(self.client.get(reverse("dashboard:index")), "CD Projekt Red")
        url = reverse("dashboard:instrument_rename", args=[instrument.pk])
        self.client.post(url, {"display_name": "  CD Projekt  "})
        instrument.refresh_from_db()
        self.assertEqual(instrument.label, "CD Projekt")
        self.client.post(url, {"display_name": ""})
        instrument.refresh_from_db()
        self.assertEqual(instrument.label, "CDR.WA")

    def test_duplicate_labels_get_symbol_in_chart_names(self):
        """Dwie serie o tej samej krótkiej nazwie dostają na wykresie symbol, żeby się nie nadpisały."""
        from .views import chart_names

        a, b = (Instrument(pk=pk, symbol=s, display_name="Orlen") for pk, s in ((1, "PKN.WA"), (2, "PSKOF")))
        self.assertEqual(chart_names([a, b]), {1: "Orlen (PKN.WA)", 2: "Orlen (PSKOF)"})

    def test_search_endpoint_marks_added_instruments(self):
        """Podpowiedzi zawierają znacznik instrumentów już dodanych, a błąd wyszukiwarki trafia do pola `error`."""
        Instrument.objects.create(symbol="PKN.WA", name="Orlen", instrument_type="stock", currency="PLN")
        orlen = {"instrument_type": "stock", "name": "Orlen S.A.", "display_name": "Orlen"}
        hits = [{"symbol": "PKN.WA", "exchange": "WSE", **orlen}, {"symbol": "PSKOF", "exchange": "OTC", **orlen}]
        url = reverse("dashboard:instrument_search")
        with mock.patch("dashboard.views.search_instruments", return_value=hits) as search:
            data = self.client.get(url, {"q": "orlen", "type": "stock"}).json()
            self.assertEqual([r["added"] for r in data["results"]], [True, False])
            self.assertEqual(self.client.get(url, {"q": "o", "type": "stock"}).json(), {"results": []})
            self.assertEqual(self.client.get(url, {"q": "orlen", "type": "fx"}).json(), {"results": []})
            search.assert_called_once_with("orlen", "stock")
        with mock.patch("dashboard.views.search_instruments", side_effect=RuntimeError("Yahoo nie odpowiada")):
            response = self.client.get(url, {"q": "orlen", "type": "stock"})
        self.assertEqual((response.status_code, response.json()["error"]), (502, "Yahoo nie odpowiada"))

    def test_add_passes_display_name_from_suggestion(self):
        """Krótka nazwa wybrana z podpowiedzi trafia do polecenia collectora."""
        with mock.patch("dashboard.views.run_collector", return_value=RunResult(ok=False)) as run:
            self.client.post(reverse("dashboard:instrument_add"), {
                "symbol": "pkn.wa", "instrument_type": "stock", "display_name": "Orlen",
            })
        run.assert_called_once_with("add", "PKN.WA", "--type", "stock", "--display-name", "Orlen")


class CurrencyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.aaa = Instrument.objects.create(symbol="AAA", name="AAA", instrument_type="stock", currency="USD")
        cls.cdr = Instrument.objects.create(symbol="CDR.WA", name="CDR", instrument_type="stock", currency="PLN")
        # Piątek 2026-11-20 i poniedziałek 2026-11-23; w weekend obowiązuje kurs z piątku.
        for day, close in ((20, 100), (23, 110)):
            Quote.objects.create(
                instrument=cls.aaa, trade_date=datetime.date(2026, 11, day), open=Decimal(close),
                high=Decimal(close), low=Decimal(close), close=Decimal(close), volume=Decimal(7), source="test",
            )
        for currency, day, rate in (("USD", 20, "4.0"), ("USD", 23, "4.2"), ("EUR", 20, "4.5")):
            ExchangeRate.objects.create(currency=currency, rate_date=datetime.date(2026, 11, day), rate_pln=Decimal(rate))

    def test_factors_follow_last_published_rate(self):
        """Mnożnik dnia bez tabeli NBP to kurs z poprzedniej tabeli; kurs krzyżowy liczony jest przez złotego."""
        factors = analysis.fx_factors("USD", "PLN", datetime.date(2026, 11, 20))
        self.assertEqual([factors[f"2026-11-{d}"] for d in (20, 22, 23)], [4.0, 4.0, 4.2])
        self.assertAlmostEqual(analysis.fx_factors("USD", "EUR", datetime.date(2026, 11, 20)).iloc[0], 4.0 / 4.5)
        self.assertEqual(analysis.fx_factors("USDT", "USD", datetime.date(2026, 11, 20)).iloc[0], 1.0)
        self.assertIsNone(analysis.fx_factors("GBP", "PLN", datetime.date(2026, 11, 20)))

    def test_frame_prices_are_converted_and_volume_is_not(self):
        """Ceny notowań przelicza kurs z dnia notowania, wolumen zostaje, a bez kursów waluta się nie zmienia."""
        start = datetime.date(2026, 11, 20)
        df = analysis.quotes_frame(self.aaa, start, "PLN")
        self.assertEqual((list(df["close"]), list(df["volume"]), df.attrs["currency"]), ([400.0, 462.0], [7.0, 7.0], "PLN"))
        self.assertEqual(analysis.quotes_frame(self.aaa, start).attrs["currency"], "USD")
        gbp = Instrument.objects.create(symbol="GBX", name="GBX", instrument_type="stock", currency="GBP")
        Quote.objects.create(
            instrument=gbp, trade_date=start, open=1, high=1, low=1, close=1, volume=1, source="test",
        )
        self.assertEqual(analysis.quotes_frame(gbp, start, "PLN").attrs["currency"], "GBP")

    def test_portfolio_in_one_currency(self):
        """W wybranej walucie portfel ma jedną część: koszt po kursie z dnia zakupu, wartość po bieżącym kursie."""
        Position.objects.create(instrument=self.aaa, quantity=1, price=100, bought_on=datetime.date(2026, 11, 20))
        Position.objects.create(instrument=self.cdr, quantity=10, price=50, bought_on=datetime.date(2026, 11, 23))
        positions = list(Position.objects.select_related("instrument"))
        (part,) = analysis.portfolio(positions, "PLN")
        self.assertEqual(part.currency, "PLN")
        self.assertEqual((part.cost, part.value), (900.0, 962.0))
        self.assertEqual(list(part.history["value"]), [400.0, 962.0])
        self.assertEqual(len(analysis.portfolio(positions)), 2)

    def test_currency_switch_is_kept_in_session(self):
        """Wybór waluty w nagłówku obowiązuje na kolejnych stronach, a pusta wartość wraca do walut notowań."""
        self.client.post(reverse("dashboard:set_currency"), {"currency": "PLN"})
        page = self.client.get(reverse("dashboard:instrument_detail", args=[self.aaa.pk]), {"days": 3650})
        self.assertContains(page, "ceny w PLN przeliczone z USD średnim kursem NBP")
        self.assertContains(page, '<option value="PLN" selected>PLN</option>', html=True)
        self.client.post(reverse("dashboard:set_currency"), {"currency": "XYZ"})
        page = self.client.get(reverse("dashboard:instrument_detail", args=[self.aaa.pk]), {"days": 3650})
        self.assertContains(page, "waluta USD")
