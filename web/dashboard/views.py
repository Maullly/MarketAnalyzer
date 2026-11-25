from datetime import timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.db.models import Count, Max
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from market.models import FetchRun, Instrument

from . import analysis, charts, exports
from .collector_runner import RunResult, run_collector
from .forms import AddInstrumentForm

PERIODS = [30, 90, 180, 365]
DEFAULT_PERIOD = 180
SELECTION_SESSION_KEY = "selected_instruments"
MESSAGE_LEVELS = {"INFO": messages.SUCCESS, "WARNING": messages.WARNING, "ERROR": messages.ERROR}


# Harmonogram uruchamia pobieranie codziennie, więc brak przebiegu dłużej niż dobę z zapasem oznacza problem.
SCHEDULE_OVERDUE_AFTER = timedelta(hours=26)
HISTORY_SIZE = 10


def _fetch_status() -> dict:
    """Zwraca ostatni przebieg pobierania oraz informację, czy harmonogram działa regularnie."""
    last_run = FetchRun.objects.first()
    last_scheduled = FetchRun.objects.filter(trigger=FetchRun.Trigger.SCHEDULE).first()
    overdue = last_scheduled is not None and timezone.now() - last_scheduled.started_at > SCHEDULE_OVERDUE_AFTER
    return {"last_run": last_run, "last_scheduled": last_scheduled, "schedule_overdue": overdue}


def _period(request) -> int:
    try:
        days = int(request.GET.get("days", DEFAULT_PERIOD))
    except ValueError:
        return DEFAULT_PERIOD
    return days if days in PERIODS else DEFAULT_PERIOD


def _instrument_colors() -> dict[int, str]:
    # Kolor według kolejności dodania aktywnego instrumentu, żeby nie zmieniał się przy wyborze na przeglądzie
    # ani po dodaniu kolejnych; paleta ma 8 odcieni, dalsze instrumenty są tylko w tabeli.
    ids = Instrument.objects.filter(is_active=True).order_by("pk").values_list("pk", flat=True)
    return {pk: charts.SERIES_COLORS[i] for i, pk in enumerate(ids[: len(charts.SERIES_COLORS)])}


def _selected_ids(request, active: list[Instrument]) -> set[int]:
    """Zwraca identyfikatory instrumentów wybranych na przeglądzie; wybór pamięta sesja, domyślnie wszystkie."""
    active_ids = {i.pk for i in active}
    if "select" in request.GET:
        chosen = {int(pk) for pk in request.GET.getlist("instrument") if pk.isdigit()}
        request.session[SELECTION_SESSION_KEY] = sorted(chosen)
    else:
        chosen = set(request.session.get(SELECTION_SESSION_KEY, []))
    return (chosen & active_ids) or active_ids


def _report(request, result: RunResult) -> None:
    for level, text in result.messages:
        messages.add_message(request, MESSAGE_LEVELS[level], text)


def _redirect_back(request, fallback: str):
    target = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        return redirect(target)
    return redirect(fallback)


def _overview(request, days: int) -> dict:
    """Zwraca dane przeglądu: aktywne i wybrane instrumenty, wiersze statystyk oraz ceny zamknięcia do wykresów."""
    start = timezone.localdate() - timedelta(days=days)
    colors = _instrument_colors()
    active = list(Instrument.objects.filter(is_active=True).order_by("symbol"))
    selected = _selected_ids(request, active)

    rows, closes = [], {}
    for instrument in active:
        if instrument.pk not in selected:
            continue
        df = analysis.quotes_frame(instrument, start)
        if df.empty:
            continue
        summary = analysis.summarize(df, analysis.PERIODS_PER_YEAR[instrument.instrument_type])
        rows.append({"instrument": instrument, "summary": summary, "color": colors.get(instrument.pk)})
        # Wykresy porównawcze mają tyle kolorów, ile palety; nadmiarowe instrumenty zostają w tabeli.
        if instrument.pk in colors:
            closes[instrument.symbol] = df["close"]
    return {"active": active, "selected": selected, "rows": rows, "closes": closes, "colors": colors}


def index(request):
    """Zwraca przegląd wybranych instrumentów: tabelę statystyk, porównanie wyników i korelację."""
    days = _period(request)
    overview = _overview(request, days)
    active, selected, rows, closes, colors = (
        overview[key] for key in ("active", "selected", "rows", "closes", "colors")
    )

    context = {
        **_fetch_status(),
        "days": days,
        "periods": PERIODS,
        "rows": rows,
        "uncharted": [row["instrument"].symbol for row in rows if not row["color"]],
        "choices": [{"instrument": i, "color": colors.get(i.pk), "checked": i.pk in selected} for i in active],
    }
    if closes:
        symbol_colors = {row["instrument"].symbol: row["color"] for row in rows if row["color"]}
        context["comparison_chart"] = charts.comparison_chart(analysis.normalized(closes), symbol_colors)
        context["plotly_js_url"] = charts.PLOTLY_JS_URL
    if len(closes) > 1:
        context["correlation_chart"] = charts.correlation_chart(analysis.returns_correlation(closes))
    return render(request, "dashboard/index.html", context)


def _benchmark_choice(request, instrument: Instrument) -> tuple[list[Instrument], Instrument | None]:
    """Zwraca możliwe punkty odniesienia (najpierw indeksy) i wybrany: z parametru `vs` albo domyślny."""
    candidates = sorted(
        Instrument.objects.filter(is_active=True).exclude(pk=instrument.pk),
        key=lambda i: (i.instrument_type != Instrument.Type.INDEX, i.symbol),
    )
    vs = request.GET.get("vs", "")
    if vs == "none":
        return candidates, None
    chosen = next((c for c in candidates if str(c.pk) == vs), None)
    return candidates, chosen or analysis.default_benchmark(instrument, candidates)


def instrument_detail(request, pk: int):
    """Zwraca analizę jednego instrumentu: statystyki, wykres ceny ze średnimi i wykres wolumenu."""
    instrument = get_object_or_404(Instrument, pk=pk)
    days = _period(request)
    df = analysis.quotes_frame(instrument, timezone.localdate() - timedelta(days=days))

    style = request.GET.get("chart")
    style = style if style in charts.CHART_STYLES else charts.CHART_STYLES[0]
    bands = request.GET.get("bb") != "0"
    skip_weekends = instrument.instrument_type != Instrument.Type.CRYPTO
    benchmarks, benchmark = _benchmark_choice(request, instrument)
    vs = str(benchmark.pk) if benchmark else "none"

    def query(**changes) -> str:
        params = {"days": days, "chart": style, "bb": int(bands), "vs": vs} | changes
        return "?" + urlencode(params)

    context = {
        "instrument": instrument,
        "days": days,
        "periods": PERIODS,
        "style": style,
        "bands": bands,
        "benchmarks": benchmarks,
        "benchmark": benchmark,
        # Linki filtrów zmieniają jeden parametr i zachowują pozostałe ustawienia widoku.
        "period_suffix": "&" + urlencode({"chart": style, "bb": int(bands), "vs": vs}),
        "style_urls": {name: query(chart=name) for name in charts.CHART_STYLES},
        "bands_toggle_url": query(bb=int(not bands)),
    }
    if not df.empty:
        context.update(
            summary=analysis.summarize(df, analysis.PERIODS_PER_YEAR[instrument.instrument_type]),
            price_chart=charts.price_chart(df, instrument.currency, style, skip_weekends, bands),
            rsi_chart=charts.rsi_chart(df, skip_weekends),
            macd_chart=charts.macd_chart(df, charts.price_format(df["close"]), skip_weekends),
            volume_chart=charts.volume_chart(df, skip_weekends),
            plotly_js_url=charts.PLOTLY_JS_URL,
        )
        if benchmark:
            benchmark_df = analysis.quotes_frame(benchmark, timezone.localdate() - timedelta(days=days))
            comparison = (
                analysis.compare_with_benchmark(df["close"], benchmark_df["close"]) if not benchmark_df.empty else None
            )
            context["comparison"] = comparison
            if comparison:
                both_crypto = Instrument.Type.CRYPTO == instrument.instrument_type == benchmark.instrument_type
                context["benchmark_chart"] = charts.benchmark_chart(
                    comparison.normalized, instrument.symbol, benchmark.symbol, skip_weekends=not both_crypto
                )
    return render(request, "dashboard/instrument_detail.html", context)


def instrument_list(request):
    """Zwraca listę wszystkich instrumentów z liczbą notowań oraz formularz dodania nowego."""
    colors = _instrument_colors()
    instruments = list(
        Instrument.objects.annotate(
            count=Count("quotes"), last=Max("quotes__trade_date"), fetched=Max("quotes__fetched_at")
        ).order_by("-is_active", "symbol")
    )
    for instrument in instruments:
        instrument.color = colors.get(instrument.pk)
    return render(request, "dashboard/instrument_list.html", {
        **_fetch_status(),
        "instruments": instruments,
        "form": AddInstrumentForm(),
        "history": FetchRun.objects.all()[:HISTORY_SIZE],
    })


@require_POST
def instrument_add(request):
    """Dodaje instrument przez collector (opis z API) i od razu pobiera jego historię notowań."""
    form = AddInstrumentForm(request.POST)
    if not form.is_valid():
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
        return redirect("dashboard:instrument_list")

    symbol, instrument_type = form.cleaned_data["symbol"], form.cleaned_data["instrument_type"]
    result = run_collector("add", symbol, "--type", instrument_type)
    _report(request, result)
    if result.ok:
        _report(request, run_collector("fetch", "--symbol", symbol, "--trigger", "web"))
    return redirect("dashboard:instrument_list")


@require_POST
def instrument_toggle(request, pk: int):
    """Przełącza widoczność instrumentu: nieaktywny znika z przeglądu i nie jest pobierany przez collector."""
    instrument = get_object_or_404(Instrument, pk=pk)
    instrument.is_active = not instrument.is_active
    instrument.save(update_fields=["is_active"])
    state = "przywrócono" if instrument.is_active else "ukryto"
    messages.success(request, f"{instrument.symbol}: {state}.")
    return redirect("dashboard:instrument_list")


@require_POST
def instrument_delete(request, pk: int):
    """Usuwa instrument razem ze wszystkimi jego notowaniami."""
    instrument = get_object_or_404(Instrument, pk=pk)
    count = instrument.quotes.count()
    instrument.delete()
    messages.success(request, f"Usunięto {instrument.symbol} oraz notowania w liczbie {count}.")
    return redirect("dashboard:instrument_list")


@require_POST
def fetch_quotes(request):
    """Pobiera najnowsze notowania wszystkich aktywnych instrumentów albo jednego, gdy podano `symbol`."""
    symbol = request.POST.get("symbol", "").strip()
    args = ["fetch", "--trigger", "web"] + (["--symbol", symbol] if symbol else [])
    _report(request, run_collector(*args))
    return _redirect_back(request, reverse("dashboard:index"))


def export_quotes(request, pk: int):
    """Zwraca plik CSV z notowaniami instrumentu w wybranym okresie (z dzienną stopą zwrotu i średnimi)."""
    instrument = get_object_or_404(Instrument, pk=pk)
    days = _period(request)
    df = analysis.quotes_frame(instrument, timezone.localdate() - timedelta(days=days))
    if df.empty:
        raise Http404("Brak notowań w wybranym okresie.")
    filename = exports.export_filename(instrument.symbol, df.index[0].date(), df.index[-1].date())
    fmt = exports.csv_format(request.GET.get("format"))
    return exports.csv_response(exports.quotes_table(df), filename, fmt, index=True)


def export_summary(request):
    """Zwraca plik CSV ze statystykami instrumentów wybranych na przeglądzie w wybranym okresie."""
    days = _period(request)
    rows = _overview(request, days)["rows"]
    if not rows:
        raise Http404("Brak notowań w wybranym okresie.")
    filename = exports.export_filename("statystyki", f"{days}dni", timezone.localdate())
    fmt = exports.csv_format(request.GET.get("format"))
    return exports.csv_response(exports.summary_table(rows), filename, fmt, index=False)
