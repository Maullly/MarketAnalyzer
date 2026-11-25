from datetime import timedelta

from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from market.models import Instrument

from . import analysis, charts

PERIODS = [30, 90, 180, 365]
DEFAULT_PERIOD = 180


def _period(request) -> int:
    try:
        days = int(request.GET.get("days", DEFAULT_PERIOD))
    except ValueError:
        return DEFAULT_PERIOD
    return days if days in PERIODS else DEFAULT_PERIOD


def _instrument_colors() -> dict[int, str]:
    # Kolor przypisany według kolejności dodania instrumentu, żeby nie zmieniał się przy filtrowaniu
    # ani po dodaniu kolejnych instrumentów.
    ids = Instrument.objects.order_by("pk").values_list("pk", flat=True)
    return {pk: charts.SERIES_COLORS[i] for i, pk in enumerate(ids[: len(charts.SERIES_COLORS)])}


def index(request):
    """Zwraca przegląd aktywnych instrumentów: tabelę statystyk, porównanie wyników i korelację."""
    days = _period(request)
    start = timezone.localdate() - timedelta(days=days)
    colors = _instrument_colors()

    rows, closes = [], {}
    for instrument in Instrument.objects.filter(is_active=True).order_by("symbol"):
        df = analysis.quotes_frame(instrument, start)
        if df.empty:
            continue
        summary = analysis.summarize(df, analysis.PERIODS_PER_YEAR[instrument.instrument_type])
        rows.append({"instrument": instrument, "summary": summary, "color": colors.get(instrument.pk)})
        # Wykresy porównawcze mają tyle kolorów, ile palety; nadmiarowe instrumenty zostają w tabeli.
        if instrument.pk in colors:
            closes[instrument.symbol] = df["close"]

    context = {"days": days, "periods": PERIODS, "rows": rows}
    if closes:
        symbol_colors = {row["instrument"].symbol: row["color"] for row in rows if row["color"]}
        context["comparison_chart"] = charts.comparison_chart(analysis.normalized(closes), symbol_colors)
        context["plotly_js_url"] = charts.PLOTLY_JS_URL
    if len(closes) > 1:
        context["correlation_chart"] = charts.correlation_chart(analysis.returns_correlation(closes))
    return render(request, "dashboard/index.html", context)


def instrument_detail(request, pk: int):
    """Zwraca analizę jednego instrumentu: statystyki, wykres ceny ze średnimi i wykres wolumenu."""
    instrument = get_object_or_404(Instrument, pk=pk)
    days = _period(request)
    df = analysis.quotes_frame(instrument, timezone.localdate() - timedelta(days=days))

    context = {"instrument": instrument, "days": days, "periods": PERIODS}
    if not df.empty:
        context.update(
            summary=analysis.summarize(df, analysis.PERIODS_PER_YEAR[instrument.instrument_type]),
            price_chart=charts.price_chart(df, instrument.currency),
            volume_chart=charts.volume_chart(df),
            plotly_js_url=charts.PLOTLY_JS_URL,
        )
    return render(request, "dashboard/instrument_detail.html", context)
