"""Wykresy Plotly dla dashboardu, zwracane jako fragmenty HTML do osadzenia w szablonie."""

from dataclasses import dataclass

import pandas as pd
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs_version

PLOTLY_JS_URL = f"https://cdn.plot.ly/plotly-{get_plotlyjs_version()}.min.js"

# Paleta kategoryczna w stałej kolejności, sprawdzona walidatorem palet (rozróżnialna przy daltonizmie).
SERIES_COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
# Po wyczerpaniu palety kolory wracają z innym wzorem linii, bo nowych odcieni nie dodajemy (patrz CLAUDE.md).
LINE_DASHES = ["solid", "dash", "dot"]
# Kolory wykresu ceny sprawdzone jako komplet (każda para rozróżnialna). Świeca wzrostowa jest pusta
# w środku, a spadkowa wypełniona, więc kierunek widać także bez rozróżniania barw.
UP, DOWN = "#008a17", "#ec4647"
SMA_COLORS = {"sma_20": "#257de0", "sma_50": "#f2a600"}
CLOSE_LINE = UP
# Wstęgi Bollingera otaczają SMA 20, więc mają jej odcień: cienkie krawędzie i przejrzyste wypełnienie.
BAND_LINE = "rgba(37, 125, 224, 0.45)"
BAND_FILL = "rgba(37, 125, 224, 0.08)"
# RSI ma osobny wykres z jedną serią; fiolet odróżnia go od serii na wykresie ceny nad nim.
RSI_COLOR = "#6a4ce2"
RSI_ZONE = "#f4f4f4"

TEXT_PRIMARY = "#191919"
TEXT_SECONDARY = "#666666"
SURFACE = "#ffffff"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
# Skala rozbieżna dla korelacji: niebieski (ujemna), szary (brak związku), czerwony (dodatnia).
# Końce są celowo jasne, żeby ciemne wartości w komórkach pozostały czytelne.
DIVERGING = [[0.0, "#519ced"], [0.25, "#b6d5f8"], [0.5, "#efefef"], [0.75, "#f8c0c0"], [1.0, "#ee6b6b"]]
FONT = "system-ui, -apple-system, Segoe UI, sans-serif"
# Polski słownik i formaty rejestruje plik statyczny plotly-locale-pl.js ładowany w szablonie.
CONFIG = {"displaylogo": False, "responsive": True, "locale": "pl", "modeBarButtonsToRemove": ["select2d", "lasso2d"]}

HOVER_DATE = "%-d %b %Y"
HOVER_TIME = "%-d %b %Y, %H:%M"
DATE_TICKS = [
    {"dtickrange": [None, 86_400_000], "value": "%H:%M<br>%-d %b"},
    {"dtickrange": [86_400_000, "M1"], "value": "%-d %b"},
    {"dtickrange": ["M1", "M12"], "value": "%b %Y"},
    {"dtickrange": ["M12", None], "value": "%Y"},
]
VOLUME_UNITS = [(1e9, "mld"), (1e6, "mln"), (1e3, "tys.")]
CHART_STYLES = ("candles", "line")


def _layout(fig: go.Figure, height: int, legend: bool = True) -> go.Figure:
    fig.update_layout(
        height=height,
        margin={"l": 64, "r": 24, "t": 40 if legend else 16, "b": 40},
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        separators=", ",
        font={"family": FONT, "color": TEXT_SECONDARY, "size": 12},
        hoverlabel={"font": {"family": FONT, "color": TEXT_PRIMARY}, "bgcolor": SURFACE, "bordercolor": AXIS},
        showlegend=legend,
        legend={"orientation": "h", "x": 0, "y": 1.02, "yanchor": "bottom", "font": {"color": TEXT_PRIMARY}},
    )
    fig.update_xaxes(showgrid=False, linecolor=AXIS, ticks="outside", tickcolor=AXIS)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, linecolor=AXIS)
    return fig


@dataclass(frozen=True)
class TimeAxis:
    """Oś czasu wykresu: odcinki bez notowań do pominięcia i format daty w dymku."""

    rangebreaks: tuple[dict, ...] = ()
    hoverformat: str = HOVER_DATE

    @classmethod
    def daily(cls, skip_weekends: bool) -> "TimeAxis":
        """Oś notowań dziennych; dla akcji bez weekendów, żeby świece i słupki stały obok siebie."""
        return cls(rangebreaks=({"bounds": ["sat", "mon"]},) if skip_weekends else ())

    @classmethod
    def hourly(cls, index: pd.DatetimeIndex) -> "TimeAxis":
        """Oś świec godzinowych z pominięciem przerw dłuższych niż świeca (noce, weekendy, święta)."""
        times = _wall_time(index)
        gaps = index.to_series().diff() > pd.Timedelta(hours=1)
        breaks = tuple(
            {"bounds": [(times[i - 1] + pd.Timedelta(hours=1)).isoformat(), times[i].isoformat()]}
            for i in gaps.to_numpy().nonzero()[0]
        )
        return cls(rangebreaks=breaks, hoverformat=HOVER_TIME)


def _wall_time(index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    # Plotly nie obsługuje stref czasowych, więc dostaje sam czas lokalny bez przesunięcia względem UTC.
    return index.tz_localize(None) if index.tz is not None else index


def _date_axis(fig: go.Figure, axis: TimeAxis) -> None:
    fig.update_xaxes(
        type="date", tickformatstops=DATE_TICKS, hoverformat=axis.hoverformat, rangebreaks=list(axis.rangebreaks)
    )


def _html(fig: go.Figure) -> str:
    return fig.to_html(full_html=False, include_plotlyjs=False, config=CONFIG)


def _end_label(fig: go.Figure, series: pd.Series, text: str, yshift: int = 0) -> None:
    fig.add_annotation(
        x=_wall_time(series.index)[-1], y=series.iloc[-1], text=text, showarrow=False,
        xanchor="left", xshift=6, yshift=yshift, font={"color": TEXT_PRIMARY, "size": 11},
    )


def price_format(close: pd.Series) -> str:
    """Zwraca format liczby d3 z liczbą miejsc po przecinku dobraną do poziomu ceny."""
    level = close.abs().median()
    decimals = 2 if level >= 10 else 4 if level >= 0.1 else 8
    return f",.{decimals}f"


def volume_unit(volume: pd.Series) -> tuple[float, str]:
    """Zwraca dzielnik i polską nazwę jednostki wolumenu (tys., mln, mld) dobrane do największej wartości."""
    peak = volume.max()
    for divisor, name in VOLUME_UNITS:
        if peak >= divisor:
            return divisor, name
    return 1.0, ""


def price_chart(
    df: pd.DataFrame, currency: str, style: str = "candles", axis: TimeAxis = TimeAxis(), bands: bool = True
) -> str:
    """Wykres ceny (świece albo linia zamknięcia) ze średnimi SMA 20 i SMA 50 oraz opcjonalnie wstęgami Bollingera."""
    fmt = price_format(df["close"])
    fig = go.Figure()
    if bands:
        _bollinger_traces(fig, df, fmt)
    if style == "candles":
        fig.add_trace(go.Candlestick(
            x=_wall_time(df.index), open=df["open"], high=df["high"], low=df["low"], close=df["close"],
            name="Notowania",
            increasing={"line": {"color": UP, "width": 1}, "fillcolor": SURFACE},
            decreasing={"line": {"color": DOWN, "width": 1}, "fillcolor": DOWN},
            hovertemplate=(
                f"Otwarcie: %{{open:{fmt}}}<br>Maks.: %{{high:{fmt}}}<br>"
                f"Min.: %{{low:{fmt}}}<br>Zamknięcie: %{{close:{fmt}}} {currency}<extra></extra>"
            ),
        ))
        fig.update_xaxes(rangeslider={"visible": False})
    else:
        fig.add_trace(go.Scatter(
            x=_wall_time(df.index), y=df["close"], name="Zamknięcie", mode="lines",
            line={"color": CLOSE_LINE, "width": 2},
            hovertemplate=f"Zamknięcie: %{{y:{fmt}}} {currency}<extra></extra>",
        ))
        _end_label(fig, df["close"], "Zamknięcie")

    for column, color in SMA_COLORS.items():
        series = df[column].dropna()
        if series.empty:
            continue
        label = column.replace("sma_", "SMA ")
        fig.add_trace(go.Scatter(
            x=_wall_time(series.index), y=series, name=label, mode="lines", line={"color": color, "width": 2},
            hovertemplate=f"{label}: %{{y:{fmt}}}<extra></extra>",
        ))
        _end_label(fig, series, label)

    fig.update_layout(hovermode="x unified", yaxis_title=currency)
    fig.update_yaxes(tickformat=fmt.replace("f", "~f"))
    fig.update_xaxes(showspikes=True, spikemode="across", spikethickness=1, spikecolor=AXIS, spikedash="solid")
    _date_axis(fig, axis)
    return _html(_layout(fig, height=440))


def _bollinger_traces(fig: go.Figure, df: pd.DataFrame, fmt: str) -> None:
    upper, lower = df["bb_upper"].dropna(), df["bb_lower"].dropna()
    if upper.empty:
        return
    # Dolna krawędź wypełnia pole do górnej, a obie krawędzie przełącza jeden wpis legendy.
    common = {"mode": "lines", "line": {"color": BAND_LINE, "width": 1}, "legendgroup": "bollinger"}
    fig.add_trace(go.Scatter(
        x=_wall_time(upper.index), y=upper, name="Wstęgi Bollingera (20, 2σ)", **common,
        hovertemplate=f"Górna wstęga: %{{y:{fmt}}}<extra></extra>",
    ))
    fig.add_trace(go.Scatter(
        x=_wall_time(lower.index), y=lower, name="Dolna wstęga", showlegend=False, fill="tonexty", fillcolor=BAND_FILL,
        **common, hovertemplate=f"Dolna wstęga: %{{y:{fmt}}}<extra></extra>",
    ))


def rsi_chart(df: pd.DataFrame, axis: TimeAxis = TimeAxis()) -> str:
    """Wykres RSI 14 w skali 0-100 z zaznaczonymi progami wyprzedania (30) i wykupienia (70)."""
    series = df["rsi_14"].dropna()
    fig = go.Figure(go.Scatter(
        x=_wall_time(series.index), y=series, name="RSI 14", mode="lines", line={"color": RSI_COLOR, "width": 2},
        hovertemplate="RSI 14: %{y:.1f}<extra></extra>",
    ))
    fig.add_hrect(y0=30, y1=70, fillcolor=RSI_ZONE, line_width=0, layer="below")
    # Podpisy progów stoją na prawym marginesie, poza obszarem danych, żeby nie zasłaniały linii RSI.
    for level, text in ((70, "wykupienie"), (30, "wyprzedanie")):
        fig.add_hline(y=level, line={"color": AXIS, "width": 1})
        fig.add_annotation(
            xref="paper", x=1, y=level, text=text, showarrow=False, xanchor="left", xshift=6,
            font={"color": TEXT_SECONDARY, "size": 11},
        )
    fig.update_layout(hovermode="x unified")
    fig.update_yaxes(range=[0, 100], tickvals=[0, 30, 50, 70, 100], showgrid=False)
    _date_axis(fig, axis)
    _layout(fig, height=220, legend=False)
    fig.update_layout(margin={"r": 90})
    return _html(fig)


def macd_chart(df: pd.DataFrame, fmt: str, axis: TimeAxis = TimeAxis()) -> str:
    """Wykres MACD (12, 26, 9): histogram różnicy oraz linie MACD i sygnału na wspólnej osi."""
    data = df[["macd", "macd_signal", "macd_hist"]].dropna()
    fig = go.Figure()
    # Kolory histogramu jak przy świecach: zielony nad zerem, czerwony pod zerem; znak widać też po położeniu.
    # Histogram ma dwa kolory, więc nie trafia do legendy (pokazałaby tylko jeden) - opisuje go tekst nad wykresem.
    fig.add_trace(go.Bar(
        x=_wall_time(data.index), y=data["macd_hist"], name="Histogram", showlegend=False,
        marker={"color": [UP if v >= 0 else DOWN for v in data["macd_hist"]], "line": {"width": 0}},
        hovertemplate=f"Histogram: %{{y:{fmt}}}<extra></extra>",
    ))
    for column, label, color in (("macd", "MACD", SMA_COLORS["sma_20"]), ("macd_signal", "Sygnał", SMA_COLORS["sma_50"])):
        fig.add_trace(go.Scatter(
            x=_wall_time(data.index), y=data[column], name=label, mode="lines", line={"color": color, "width": 2},
            hovertemplate=f"{label}: %{{y:{fmt}}}<extra></extra>",
        ))
    fig.add_hline(y=0, line={"color": AXIS, "width": 1})
    fig.update_layout(hovermode="x unified", bargap=0.2)
    fig.update_yaxes(tickformat=fmt.replace("f", "~f"))
    _date_axis(fig, axis)
    return _html(_layout(fig, height=260))


def benchmark_chart(normalized: pd.DataFrame, symbol: str, benchmark_symbol: str, axis: TimeAxis) -> str:
    """Wykres instrumentu i punktu odniesienia przeskalowanych do 100 na pierwszym wspólnym notowaniu."""
    fig = go.Figure()
    # Instrument ma kolor, punkt odniesienia jest wyciszony na szaro - uwaga zostaje na instrumencie.
    series = (("benchmark", benchmark_symbol, TEXT_SECONDARY), ("instrument", symbol, SERIES_COLORS[0]))
    shifts = _label_shifts(normalized.iloc[-1], normalized.max().max() - normalized.min().min())
    for column, label, color in series:
        line = normalized[column]
        fig.add_trace(go.Scatter(
            x=_wall_time(line.index), y=line, name=label, mode="lines", line={"color": color, "width": 2},
            hovertemplate=f"{label}: %{{y:,.1f}}<extra></extra>",
        ))
        _end_label(fig, line, label, shifts[column])
    fig.add_hline(y=100, line={"color": AXIS, "width": 1})
    fig.update_layout(hovermode="x unified", yaxis_title="wartość (start = 100)")
    _date_axis(fig, axis)
    _layout(fig, height=360)
    fig.update_layout(margin={"r": 90})
    return _html(fig)


def _label_shifts(last: pd.Series, value_range: float) -> dict[str, int]:
    """Rozsuwa w pionie podpisy końców dwóch linii, gdy kończą się zbyt blisko siebie."""
    shifts = {name: 0 for name in last.index}
    if value_range > 0 and abs(last.iloc[0] - last.iloc[1]) < value_range * 0.05:
        higher, lower = last.sort_values(ascending=False).index
        shifts[higher], shifts[lower] = 7, -7
    return shifts


def volume_chart(df: pd.DataFrame, axis: TimeAxis = TimeAxis()) -> str:
    """Wykres słupkowy wolumenu każdej świecy (jedna seria, bez legendy), w jednostkach tys./mln/mld."""
    divisor, unit = volume_unit(df["volume"])
    fig = go.Figure(go.Bar(
        x=_wall_time(df.index), y=df["volume"] / divisor, customdata=df["volume"],
        marker={"color": SERIES_COLORS[0], "line": {"width": 0}},
        hovertemplate="Wolumen: %{customdata:,.0f}<extra></extra>",
    ))
    fig.update_layout(bargap=0.2, yaxis_title=unit or None, hovermode="x unified")
    fig.update_yaxes(tickformat=",~f")
    _date_axis(fig, axis)
    return _html(_layout(fig, height=220, legend=False))


@dataclass(frozen=True)
class SeriesStyle:
    """Wygląd serii instrumentu na wykresach: kolor z palety `SERIES_COLORS` i wzór linii z `LINE_DASHES`."""

    color: str
    dash: str

    @classmethod
    def for_slot(cls, slot: int) -> "SeriesStyle":
        """Zwraca styl dla pozycji `slot`: kolejne kolory palety, a po jej wyczerpaniu te same z kolejnym wzorem."""
        size = len(SERIES_COLORS)
        return cls(SERIES_COLORS[slot % size], LINE_DASHES[slot // size % len(LINE_DASHES)])

    @property
    def swatch_css(self) -> str:
        """Styl CSS próbki koloru w tabelach: pełny kwadrat albo ramka kreskowana lub kropkowana jak linia."""
        if self.dash == "solid":
            return f"background: {self.color}"
        border = "dashed" if self.dash == "dash" else "dotted"
        return f"border: 2px {border} {self.color}; box-sizing: border-box"


def comparison_chart(normalized_closes: pd.DataFrame, styles: dict[str, SeriesStyle]) -> str:
    """Wykres porównawczy instrumentów przeskalowanych do 100 na początku okresu."""
    fig = go.Figure()
    for symbol in normalized_closes.columns:
        series, style = normalized_closes[symbol].dropna(), styles[symbol]
        fig.add_trace(go.Scatter(
            x=_wall_time(series.index), y=series, name=symbol, mode="lines",
            line={"color": style.color, "dash": style.dash, "width": 2},
            hovertemplate=f"{symbol}: %{{y:,.1f}}<extra></extra>",
        ))
    fig.add_hline(y=100, line={"color": AXIS, "width": 1})
    fig.update_layout(hovermode="x unified", yaxis_title="wartość (start = 100)")
    _date_axis(fig, TimeAxis())
    return _html(_layout(fig, height=420))


def correlation_chart(corr: pd.DataFrame) -> str:
    """Mapa cieplna korelacji dziennych stóp zwrotu w skali od -1 do 1."""
    fig = go.Figure(go.Heatmap(
        z=corr.values, x=list(corr.columns), y=list(corr.index), zmin=-1, zmax=1, colorscale=DIVERGING,
        texttemplate="%{z:.2f}", textfont={"color": TEXT_PRIMARY},
        xgap=2, ygap=2, hovertemplate="%{y} / %{x}: %{z:.2f}<extra></extra>",
        colorbar={"thickness": 12, "outlinewidth": 0, "tickformat": ".1f"},
    ))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return _html(_layout(fig, height=60 * len(corr) + 80, legend=False))


def portfolio_chart(history: pd.DataFrame, currency: str, axis: TimeAxis) -> str:
    """Wykres dziennej wartości części portfela w jednej walucie na tle łącznego kosztu zakupu."""
    fig = go.Figure()
    # Wartość ma kolor, koszt zakupu jest wyciszony na szaro i schodkowy - zmienia się tylko przy zakupie.
    series = (("cost", "Koszt zakupu", TEXT_SECONDARY, "hv"), ("value", "Wartość", SERIES_COLORS[0], "linear"))
    shifts = _label_shifts(history.iloc[-1], history.max().max() - history.min().min())
    for column, label, color, shape in series:
        line = history[column]
        fig.add_trace(go.Scatter(
            x=_wall_time(line.index), y=line, name=label, mode="lines",
            line={"color": color, "width": 2, "shape": shape},
            hovertemplate=f"{label}: %{{y:,.2f}} {currency}<extra></extra>",
        ))
        _end_label(fig, line, label, shifts[column])
    fig.update_layout(hovermode="x unified", yaxis_title=currency)
    fig.update_yaxes(tickformat=",~f")
    _date_axis(fig, axis)
    _layout(fig, height=360)
    fig.update_layout(margin={"r": 110})
    return _html(fig)
