from datetime import date, datetime, timedelta
from itertools import count
from urllib.parse import parse_qsl, urlencode

from django.contrib import messages
from django.db.models import Count, F, Max, OuterRef, Subquery
from django.db.models.functions import Coalesce
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from market.models import (
    DISPLAY_CURRENCIES, Alert, FetchRun, Instrument, IntradayQuote, Position, format_number, format_pl,
)

from . import analysis, charts, exports
from .collector_runner import RunResult, run_collector, search_instruments
from .context_processors import CURRENCY_SESSION_KEY, display_currency
from .forms import AddInstrumentForm, AlertForm, PositionForm
from .schedule_status import schedule_enabled
from .templatetags.market_format import quote_time

PERIODS = [30, 90, 180, 365]
DEFAULT_PERIOD = 180
DAILY, HOURLY = "1d", "1h"
# Okresy wykresów godzinowych w dniach; najdłuższy mieści się w historii pobieranej przez collector.
HOURLY_PERIODS = [7, 14, 30, 60]
DEFAULT_HOURLY_PERIOD = 14
# Zakres okresu wpisanego ręcznie: dla świec godzinowych do limitu historii Yahoo (730 dni).
PERIOD_RANGE = (7, 3650)
HOURLY_PERIOD_RANGE = (1, 730)
# Weekendy i święta sprawiają, że pierwsze notowanie wypada kilka dni po początku okresu.
HISTORY_SLACK_DAYS = 7
HIDDEN_SESSION_KEY = "hidden_instruments"
MESSAGE_LEVELS = {"INFO": messages.SUCCESS, "WARNING": messages.WARNING, "ERROR": messages.ERROR}


# Harmonogram uruchamia pobieranie codziennie, więc brak przebiegu dłużej niż dobę z zapasem oznacza problem.
SCHEDULE_OVERDUE_AFTER = timedelta(hours=26)
HISTORY_SIZE = 10


def _fetch_status() -> dict:
    """Zwraca ostatni przebieg pobierania oraz informację, czy harmonogram działa regularnie."""
    last_run = FetchRun.objects.first()
    last_scheduled = FetchRun.objects.filter(trigger=FetchRun.Trigger.SCHEDULE).first()
    overdue = last_scheduled is not None and timezone.now() - last_scheduled.started_at > SCHEDULE_OVERDUE_AFTER
    # Celowo wyłączony harmonogram nie jest problemem; gdy stanu nie da się sprawdzić, ostrzeżenie zostaje.
    overdue = overdue and schedule_enabled() is not False
    return {"last_run": last_run, "last_scheduled": last_scheduled, "schedule_overdue": overdue}


def _interval(request) -> str:
    return HOURLY if request.GET.get("interval") == HOURLY else DAILY


def _period_range(interval: str) -> tuple[int, int]:
    return HOURLY_PERIOD_RANGE if interval == HOURLY else PERIOD_RANGE


def _period(request, interval: str = DAILY) -> int:
    """Zwraca okres w dniach z parametru `days`; wartość spoza dozwolonego zakresu daje okres domyślny."""
    default = DEFAULT_HOURLY_PERIOD if interval == HOURLY else DEFAULT_PERIOD
    low, high = _period_range(interval)
    try:
        days = int(request.GET.get("days", default))
    except ValueError:
        return default
    return days if low <= days <= high else default


def _history_from(first_day: date | None, days: int) -> date | None:
    """Zwraca dzień pierwszego notowania, gdy zapisana historia jest wyraźnie krótsza niż okres, inaczej None."""
    start = timezone.localdate() - timedelta(days=days - HISTORY_SLACK_DAYS)
    return first_day if first_day is not None and first_day > start else None


def _frame(instrument: Instrument, days: int, interval: str, currency: str | None = None):
    """Zwraca notowania instrumentu z ostatnich `days` dni w interwale dziennym albo godzinowym, w walucie `currency`."""
    if interval == HOURLY:
        return analysis.intraday_frame(instrument, timezone.now() - timedelta(days=days), currency)
    return analysis.quotes_frame(instrument, timezone.localdate() - timedelta(days=days), currency)


def _time_axis(instrument: Instrument, index, interval: str, skip_weekends: bool | None = None) -> charts.TimeAxis:
    if interval == HOURLY:
        return charts.TimeAxis.hourly(index)
    if skip_weekends is None:
        skip_weekends = instrument.instrument_type != Instrument.Type.CRYPTO
    return charts.TimeAxis.daily(skip_weekends)


def _instrument_colors() -> dict[int, charts.SeriesStyle]:
    """Zwraca styl serii każdego aktywnego instrumentu; instrumentom bez stylu przydziela najniższe wolne pozycje."""
    active = list(Instrument.objects.filter(is_active=True).order_by("pk"))
    used = {i.color_slot for i in active}
    free = (slot for slot in count() if slot not in used)
    for instrument in active:
        if instrument.color_slot is None:
            instrument.color_slot = next(free)
            instrument.save(update_fields=["color_slot"])
    return {i.pk: charts.SeriesStyle.for_slot(i.color_slot) for i in active}


def _selected_ids(request, active: list[Instrument]) -> set[int]:
    """Zwraca identyfikatory instrumentów widocznych na przeglądzie: aktywne poza usuniętymi z widoku w tej sesji."""
    # Sesja pamięta usunięte z widoku, a nie wybrane, żeby nowo dodany instrument od razu był widoczny.
    return {i.pk for i in active} - set(request.session.get(HIDDEN_SESSION_KEY, []))


def chart_names(instruments: list[Instrument]) -> dict[int, str]:
    """Zwraca nazwy serii wykresów: krótka nazwa, a przy powtórzeniu krótka nazwa z symbolem."""
    labels = [i.label for i in instruments]
    return {i.pk: i.label if labels.count(i.label) == 1 else f"{i.label} ({i.symbol})" for i in instruments}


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
    currency = display_currency(request)
    colors = _instrument_colors()
    active = sorted(Instrument.objects.filter(is_active=True), key=lambda i: i.label.lower())
    selected = _selected_ids(request, active)

    names = chart_names(active)
    rows, closes = [], {}
    for instrument in active:
        if instrument.pk not in selected:
            continue
        df = analysis.quotes_frame(instrument, start, currency)
        if df.empty:
            continue
        summary = analysis.summarize(df, analysis.PERIODS_PER_YEAR[instrument.instrument_type])
        rows.append({
            "instrument": instrument, "summary": summary, "color": colors.get(instrument.pk),
            "name": names[instrument.pk], "currency": df.attrs["currency"],
        })
        closes[names[instrument.pk]] = df["close"]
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
        "rows": rows,
        "shown": [
            {"instrument": i, "color": colors.get(i.pk), **_deletion_counts(i)} for i in active if i.pk in selected
        ],
        "hidden_from_view": [i for i in active if i.pk not in selected],
        **_period_controls(days, DAILY, []),
    }
    firsts = [s.first_valid_index() for s in closes.values() if s.notna().any()]
    if firsts:
        context["history_from"] = _history_from(max(firsts).date(), days)
    if closes:
        name_colors = {row["name"]: row["color"] for row in rows}
        context["comparison_chart"] = charts.comparison_chart(analysis.normalized(closes), name_colors)
        context["plotly_js_url"] = charts.PLOTLY_JS_URL
    if len(closes) > 1:
        context["correlation_chart"] = charts.correlation_chart(analysis.returns_correlation(closes))
    return render(request, "dashboard/index.html", context)


def _period_controls(days: int, interval: str, keep: list[tuple[str, str]]) -> dict:
    """Zwraca dane filtra okresu: przyciski, zakres pola własnego okresu i parametry adresu do zachowania."""
    low, high = _period_range(interval)
    periods = HOURLY_PERIODS if interval == HOURLY else PERIODS
    return {"periods": periods, "period_min": low, "period_max": high, "period_keep": keep,
            "custom_period": days not in periods}


def _deletion_counts(instrument: Instrument) -> dict:
    """Zwraca liczby danych kasowanych razem z instrumentem (do okna potwierdzenia)."""
    return {
        "quotes_count": instrument.quotes.count() + instrument.intraday_quotes.count(),
        "positions_count": instrument.positions.count(),
        "alerts_count": instrument.alerts.count(),
    }


@require_POST
def set_currency(request):
    """Zapamiętuje w sesji walutę wyświetlania kwot; pusta albo nieznana wartość przywraca waluty notowań."""
    value = request.POST.get("currency", "")
    request.session[CURRENCY_SESSION_KEY] = value if value in DISPLAY_CURRENCIES else ""
    return _redirect_back(request, reverse("dashboard:index"))


@require_POST
def overview_visibility(request, pk: int):
    """Usuwa instrument z widoku przeglądu (`action=hide`) albo przywraca go (`action=show`); dane zostają."""
    instrument = get_object_or_404(Instrument, pk=pk)
    hidden = set(request.session.get(HIDDEN_SESSION_KEY, []))
    if request.POST.get("action") == "show":
        hidden.discard(instrument.pk)
    else:
        hidden.add(instrument.pk)
        messages.success(request, f"{instrument.label} usunięto z widoku. Przywrócisz go listą „Dodaj do widoku”.")
    request.session[HIDDEN_SESSION_KEY] = sorted(hidden)
    return _redirect_back(request, reverse("dashboard:index"))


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
    """Zwraca analizę jednego instrumentu na świecach dziennych albo godzinowych: statystyki, wskaźniki i wolumen."""
    instrument = get_object_or_404(Instrument, pk=pk)
    interval = _interval(request)
    days = _period(request, interval)
    currency = display_currency(request)
    df = _frame(instrument, days, interval, currency)
    price_currency = df.attrs.get("currency", instrument.currency)

    style = request.GET.get("chart")
    style = style if style in charts.CHART_STYLES else charts.CHART_STYLES[0]
    bands = request.GET.get("bb") != "0"
    benchmarks, benchmark = _benchmark_choice(request, instrument)
    vs = str(benchmark.pk) if benchmark else "none"

    def params(**changes) -> str:
        """Zwraca parametry adresu z bieżącymi ustawieniami widoku; zmiana na None usuwa parametr."""
        values = {"interval": interval, "days": days, "chart": style, "bb": int(bands), "vs": vs} | changes
        # Interwał dzienny jest domyślny, więc nie trafia do adresu.
        return urlencode({k: v for k, v in values.items() if v is not None and (k, v) != ("interval", DAILY)})

    def query(**changes) -> str:
        return "?" + params(**changes)

    context = {
        "instrument": instrument,
        "price_currency": price_currency,
        "interval": interval,
        "hourly": interval == HOURLY,
        # Wskaźniki liczone są na świecach, więc ich okresy podajemy w godzinach albo dniach.
        "unit": "godzin" if interval == HOURLY else "dni",
        "days": days,
        **_period_controls(days, interval, parse_qsl(params(days=None))),
        "style": style,
        "bands": bands,
        "benchmarks": benchmarks,
        "benchmark": benchmark,
        # Linki filtrów zmieniają jeden parametr i zachowują pozostałe ustawienia widoku.
        "period_suffix": "&" + params(days=None),
        "style_urls": {name: query(chart=name) for name in charts.CHART_STYLES},
        "bands_toggle_url": query(bb=int(not bands)),
        # Zmiana interwału wraca do domyślnego okresu, bo okresy obu interwałów są różne.
        "interval_urls": {
            DAILY: query(interval=DAILY, days=DEFAULT_PERIOD),
            HOURLY: query(interval=HOURLY, days=DEFAULT_HOURLY_PERIOD),
        },
        "position_form": PositionForm(initial=_position_initial(str(instrument.pk))),
        "alert_form": AlertForm(),
    }
    if not df.empty:
        if interval == DAILY:
            context["history_from"] = _history_from(df.index[0].date(), days)
        axis = _time_axis(instrument, df.index, interval)
        context.update(
            summary=analysis.summarize(df, analysis.bars_per_year(df, instrument.instrument_type)),
            price_chart=charts.price_chart(df, price_currency, style, axis, bands),
            rsi_chart=charts.rsi_chart(df, axis),
            macd_chart=charts.macd_chart(df, charts.price_format(df["close"]), axis),
            volume_chart=charts.volume_chart(df, axis),
            plotly_js_url=charts.PLOTLY_JS_URL,
        )
        if benchmark:
            benchmark_df = _frame(benchmark, days, interval, currency)
            comparison = (
                analysis.compare_with_benchmark(df["close"], benchmark_df["close"]) if not benchmark_df.empty else None
            )
            context["comparison"] = comparison
            if comparison:
                both_crypto = Instrument.Type.CRYPTO == instrument.instrument_type == benchmark.instrument_type
                names = chart_names([instrument, benchmark])
                context["benchmark_chart"] = charts.benchmark_chart(
                    comparison.normalized, names[instrument.pk], names[benchmark.pk],
                    _time_axis(instrument, comparison.normalized.index, interval, skip_weekends=not both_crypto),
                )
    return render(request, "dashboard/instrument_detail.html", context)


def _related_count(model) -> Coalesce:
    """Zwraca podzapytanie z liczbą wierszy `model` należących do instrumentu (do adnotacji listy instrumentów)."""
    rows = model.objects.filter(instrument=OuterRef("pk")).order_by().values("instrument")
    return Coalesce(Subquery(rows.annotate(n=Count("pk")).values("n")), 0)


def instrument_list(request):
    """Zwraca listę wszystkich instrumentów z liczbą notowań oraz formularz dodania nowego."""
    colors = _instrument_colors()
    # Pozostałe tabele przez podzapytania: kolejne złączenie w tym samym zapytaniu mnożyłoby liczby notowań.
    intraday = IntradayQuote.objects.filter(instrument=OuterRef("pk")).order_by().values("instrument")
    instruments = list(
        Instrument.objects.annotate(
            count=Count("quotes"),
            last=Max("quotes__trade_date"),
            hourly_count=_related_count(IntradayQuote),
            hourly_last=Subquery(intraday.annotate(last=Max("timestamp")).values("last")),
            positions_count=_related_count(Position),
            alerts_count=_related_count(Alert),
        )
    )
    instruments.sort(key=lambda i: (not i.is_active, i.label.casefold()))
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
    display_name = form.cleaned_data["display_name"]
    result = run_collector(
        "add", symbol, "--type", instrument_type, *(["--display-name", display_name] if display_name else [])
    )
    _report(request, result)
    if result.ok:
        _report(request, run_collector("fetch", "--symbol", symbol, "--trigger", "web"))
    return redirect("dashboard:instrument_list")


@require_POST
def instrument_toggle(request, pk: int):
    """Przełącza widoczność instrumentu: nieaktywny znika z przeglądu i nie jest pobierany przez collector."""
    instrument = get_object_or_404(Instrument, pk=pk)
    instrument.is_active = not instrument.is_active
    if not instrument.is_active:
        instrument.color_slot = None
    instrument.save(update_fields=["is_active", "color_slot"])
    state = "przywrócono" if instrument.is_active else "ukryto"
    messages.success(request, f"{instrument.label}: {state}.")
    return redirect("dashboard:instrument_list")


@require_POST
def instrument_delete(request, pk: int):
    """Usuwa instrument razem z notowaniami (dziennymi i godzinowymi), pozycjami portfela i alertami."""
    instrument = get_object_or_404(Instrument, pk=pk)
    count = instrument.quotes.count() + instrument.intraday_quotes.count()
    positions, alerts = instrument.positions.count(), instrument.alerts.count()
    instrument.delete()
    extra = "".join(
        f", {label}: {n}" for label, n in (("pozycje portfela", positions), ("alerty", alerts)) if n
    )
    messages.success(request, f"Usunięto {instrument.label} oraz notowania w liczbie {count}{extra}.")
    return _redirect_back(request, reverse("dashboard:instrument_list"))


@require_POST
def instrument_rename(request, pk: int):
    """Zmienia krótką nazwę instrumentu; pusta nazwa przywraca wyświetlanie symbolu."""
    instrument = get_object_or_404(Instrument, pk=pk)
    instrument.display_name = request.POST.get("display_name", "").strip()[:60]
    instrument.save(update_fields=["display_name"])
    messages.success(request, f"{instrument.symbol} wyświetla się teraz jako „{instrument.label}”.")
    return redirect("dashboard:instrument_list")


def instrument_search(request):
    """Zwraca podpowiedzi instrumentów typu `type` dla zapytania `q` jako JSON (pole `results` albo `error`)."""
    query = request.GET.get("q", "").strip()
    instrument_type = request.GET.get("type", "")
    if len(query) < 2 or instrument_type not in Instrument.Type.values:
        return JsonResponse({"results": []})
    try:
        results = search_instruments(query[:50], instrument_type)
    except RuntimeError as exc:
        return JsonResponse({"results": [], "error": str(exc)}, status=502)
    known = set(Instrument.objects.values_list("symbol", "instrument_type"))
    for result in results:
        result["added"] = (result["symbol"], result["instrument_type"]) in known
    return JsonResponse({"results": results})


@require_POST
def fetch_quotes(request):
    """Pobiera najnowsze notowania wszystkich aktywnych instrumentów albo jednego, gdy podano `symbol`.

    Z parametrem `days` pobiera notowania dzienne z tylu ostatnich dni, np. żeby uzupełnić dłuższą historię.
    """
    symbol = request.POST.get("symbol", "").strip()
    days = request.POST.get("days", "")
    args = ["fetch", "--trigger", "web"] + (["--symbol", symbol] if symbol else [])
    if days.isdecimal() and PERIOD_RANGE[0] <= int(days) <= PERIOD_RANGE[1]:
        args += ["--days", days, "--interval", DAILY]
    _report(request, run_collector(*args))
    return _redirect_back(request, reverse("dashboard:index"))


def export_quotes(request, pk: int):
    """Zwraca plik CSV z notowaniami instrumentu (dziennymi albo godzinowymi) w wybranym okresie ze wskaźnikami."""
    instrument = get_object_or_404(Instrument, pk=pk)
    interval = _interval(request)
    df = _frame(instrument, _period(request, interval), interval, display_currency(request))
    if df.empty:
        raise Http404("Brak notowań w wybranym okresie.")
    hourly = interval == HOURLY
    converted = [df.attrs["currency"]] if df.attrs["currency"] != instrument.currency else []
    parts = [instrument.symbol, *([HOURLY] if hourly else []), *converted, df.index[0].date(), df.index[-1].date()]
    fmt = exports.csv_format(request.GET.get("format"))
    return exports.csv_response(exports.quotes_table(df, hourly), exports.export_filename(*parts), fmt, index=True)


def export_summary(request):
    """Zwraca plik CSV ze statystykami instrumentów wybranych na przeglądzie w wybranym okresie."""
    days = _period(request)
    rows = _overview(request, days)["rows"]
    if not rows:
        raise Http404("Brak notowań w wybranym okresie.")
    filename = exports.export_filename("statystyki", f"{days}dni", timezone.localdate())
    fmt = exports.csv_format(request.GET.get("format"))
    return exports.csv_response(exports.summary_table(rows), filename, fmt, index=False)


def alert_list(request):
    """Zwraca listę alertów (najpierw wyzwolone) z bieżącą wartością warunku oraz formularz nowego alertu."""
    alerts = list(
        Alert.objects.select_related("instrument").order_by(
            F("triggered_at").desc(nulls_last=True), "instrument__symbol", "created_at"
        )
    )
    for alert in alerts:
        alert.current = alert.current_value()
    # Link „Dodaj alert” ze strony instrumentu podaje instrument w parametrze, żeby był już wybrany.
    form = AlertForm(initial={"instrument": request.GET.get("instrument")})
    return render(request, "dashboard/alert_list.html", {"alerts": alerts, "form": form})


@require_POST
def alert_add(request):
    """Dodaje alert; warunek sprawdzi collector przy najbliższym pobraniu notowań."""
    form = AlertForm(request.POST)
    if form.is_valid():
        alert = form.save()
        messages.success(request, f"Dodano alert {alert}. Zostanie sprawdzony przy najbliższym pobraniu danych.")
    else:
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
    return _redirect_back(request, "dashboard:alert_list")


@require_POST
def alert_rearm(request, pk: int):
    """Przywraca wyzwolony alert do oczekiwania."""
    alert = get_object_or_404(Alert, pk=pk)
    alert.rearm()
    messages.success(request, f"Alert {alert} znowu czeka na spełnienie warunku.")
    return redirect("dashboard:alert_list")


@require_POST
def alert_delete(request, pk: int):
    """Usuwa alert."""
    alert = get_object_or_404(Alert, pk=pk)
    alert.delete()
    messages.success(request, f"Usunięto alert {alert}.")
    return redirect("dashboard:alert_list")


def _portfolio_parts(request) -> list[analysis.CurrencyPortfolio]:
    positions = list(Position.objects.select_related("instrument"))
    return analysis.portfolio(positions, display_currency(request))


def _position_initial(instrument_pk: str) -> dict:
    """Zwraca wartości startowe formularza zakupu: dzisiejsza data, a dla wskazanego instrumentu jego ostatnia cena."""
    initial = {"bought_on": timezone.localdate()}
    if not instrument_pk.isdecimal():
        return initial
    instrument = Instrument.objects.filter(pk=instrument_pk, is_active=True).first()
    if instrument:
        latest = instrument.latest_close()
        initial |= {"instrument": instrument.pk, "price": format_number(latest.value) if latest else None}
    return initial


def portfolio(request):
    """Zwraca portfel: dla każdej waluty sumy, zsumowane pozycje i wykres wartości, oraz listę zakupów."""
    colors = _instrument_colors()
    parts = []
    for part in _portfolio_parts(request):
        # Weekendy pomijamy, gdy w tej walucie nie ma kryptowalut notowanych codziennie.
        skip_weekends = all(h.instrument.instrument_type != Instrument.Type.CRYPTO for h in part.holdings)
        parts.append({
            "part": part,
            "holdings": [
                {"holding": h, "share_pct": part.share_pct(h), "color": colors.get(h.instrument.pk)}
                for h in part.holdings
            ],
            "chart": charts.portfolio_chart(part.history, part.currency, charts.TimeAxis.daily(skip_weekends)),
        })
    context = {
        "parts": parts,
        "positions": Position.objects.select_related("instrument").order_by("-bought_on", "-pk"),
        "form": PositionForm(initial=_position_initial(request.GET.get("instrument", ""))),
    }
    if parts:
        context["plotly_js_url"] = charts.PLOTLY_JS_URL
    return render(request, "dashboard/portfolio.html", context)


def position_price(request):
    """Zwraca JSON z podpowiedzią ceny zakupu instrumentu `instrument` w dniu `date`.

    Pole `price` to zamknięcie z tego dnia albo ostatniego wcześniejszego notowania (None, gdy brak),
    a `note` opisuje, skąd pochodzi cena. Nieznany instrument albo zła data daje 400.
    """
    pk = request.GET.get("instrument", "")
    instrument = Instrument.objects.filter(pk=pk).first() if pk.isdecimal() else None
    day = _parse_day(request.GET.get("date", ""))
    if instrument is None or day is None:
        return JsonResponse({"price": None, "note": ""}, status=400)
    close = instrument.close_on(day)
    if close is None:
        return JsonResponse({"price": None, "note": "Brak notowań z tego dnia ani wcześniejszych - wpisz cenę."})
    value, when = f"{format_pl(close.value)} {instrument.currency}", quote_time(close.at)
    if isinstance(close.at, datetime):
        note = f"Ostatnia cena z {when}: {value}."
    elif close.at == day:
        note = f"Cena zamknięcia z {when}: {value}."
    else:
        note = f"Cena zamknięcia z {when}: {value} (ostatnie notowanie przed wybranym dniem)."
    return JsonResponse({"price": format_number(close.value), "note": note})


def _parse_day(text: str) -> date | None:
    try:
        return parse_date(text)
    except ValueError:
        return None


@require_POST
def position_add(request):
    """Dodaje zakup do portfela."""
    form = PositionForm(request.POST)
    if form.is_valid():
        messages.success(request, f"Dodano do portfela: {form.save()}.")
    else:
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
    return _redirect_back(request, "dashboard:portfolio")


@require_POST
def position_delete(request, pk: int):
    """Usuwa zakup z portfela."""
    position = get_object_or_404(Position, pk=pk)
    position.delete()
    messages.success(request, f"Usunięto z portfela: {position}.")
    return redirect("dashboard:portfolio")


def export_portfolio(request):
    """Zwraca plik CSV z dzienną wartością i kosztem części portfela w walucie podanej parametrem `currency`."""
    part = next((p for p in _portfolio_parts(request) if p.currency == request.GET.get("currency")), None)
    if part is None:
        raise Http404("Brak pozycji w tej walucie.")
    filename = exports.export_filename("portfel", part.currency, timezone.localdate())
    fmt = exports.csv_format(request.GET.get("format"))
    return exports.csv_response(exports.portfolio_table(part.history), filename, fmt, index=True)
