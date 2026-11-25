"""Wykresy Plotly dla dashboardu, zwracane jako fragmenty HTML do osadzenia w szablonie."""

import pandas as pd
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs_version

PLOTLY_JS_URL = f"https://cdn.plot.ly/plotly-{get_plotlyjs_version()}.min.js"

# Paleta kategoryczna w stałej kolejności, sprawdzona walidatorem palet (rozróżnialna przy daltonizmie).
SERIES_COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
TEXT_PRIMARY = "#191919"
TEXT_SECONDARY = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
# Skala rozbieżna dla korelacji: niebieski (ujemna), szary (brak związku), czerwony (dodatnia).
# Końce są celowo jasne, żeby ciemne wartości w komórkach pozostały czytelne.
DIVERGING = [[0.0, "#519ced"], [0.25, "#b6d5f8"], [0.5, "#efefef"], [0.75, "#f8c0c0"], [1.0, "#ee6b6b"]]
FONT = "system-ui, -apple-system, Segoe UI, sans-serif"
CONFIG = {"displaylogo": False, "responsive": True, "modeBarButtonsToRemove": ["select2d", "lasso2d"]}


def _layout(fig: go.Figure, height: int, legend: bool = True) -> go.Figure:
    fig.update_layout(
        height=height,
        margin={"l": 56, "r": 24, "t": 40 if legend else 16, "b": 40},
        paper_bgcolor="#ffffff",
        plot_bgcolor="#ffffff",
        font={"family": FONT, "color": TEXT_SECONDARY, "size": 12},
        hoverlabel={"font": {"family": FONT, "color": TEXT_PRIMARY}, "bgcolor": "#ffffff", "bordercolor": AXIS},
        showlegend=legend,
        legend={"orientation": "h", "x": 0, "y": 1.02, "yanchor": "bottom", "font": {"color": TEXT_PRIMARY}},
    )
    fig.update_xaxes(showgrid=False, linecolor=AXIS, ticks="outside", tickcolor=AXIS)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, linecolor=AXIS)
    return fig


def _html(fig: go.Figure) -> str:
    return fig.to_html(full_html=False, include_plotlyjs=False, config=CONFIG)


def _end_label(fig: go.Figure, series: pd.Series, text: str) -> None:
    fig.add_annotation(
        x=series.index[-1], y=series.iloc[-1], text=text, showarrow=False,
        xanchor="left", xshift=6, font={"color": TEXT_PRIMARY, "size": 11},
    )


def price_chart(df: pd.DataFrame, currency: str) -> str:
    """Wykres ceny zamknięcia ze średnimi kroczącymi SMA 20 i SMA 50."""
    fig = go.Figure()
    lines = [("close", "Zamknięcie"), ("sma_20", "SMA 20"), ("sma_50", "SMA 50")]
    for color, (column, label) in zip(SERIES_COLORS, lines):
        series = df[column].dropna()
        if series.empty:
            continue
        fig.add_trace(go.Scatter(
            x=series.index, y=series, name=label, mode="lines", line={"color": color, "width": 2},
            hovertemplate=f"{label}: %{{y:,.2f}} {currency}<extra></extra>",
        ))
        _end_label(fig, series, label)
    fig.update_layout(hovermode="x unified", yaxis_title=currency)
    fig.update_xaxes(showspikes=True, spikemode="across", spikethickness=1, spikecolor=AXIS, spikedash="solid")
    return _html(_layout(fig, height=420))


def volume_chart(df: pd.DataFrame) -> str:
    """Wykres słupkowy dziennego wolumenu (jedna seria, bez legendy)."""
    fig = go.Figure(go.Bar(
        x=df.index, y=df["volume"], marker={"color": SERIES_COLORS[0], "line": {"width": 0}},
        hovertemplate="%{x|%Y-%m-%d}<br>Wolumen: %{y:,.0f}<extra></extra>",
    ))
    fig.update_layout(bargap=0.2)
    return _html(_layout(fig, height=200, legend=False))


def comparison_chart(normalized_closes: pd.DataFrame, colors: dict[str, str]) -> str:
    """Wykres porównawczy instrumentów przeskalowanych do 100 na początku okresu."""
    fig = go.Figure()
    for symbol in normalized_closes.columns:
        series = normalized_closes[symbol].dropna()
        fig.add_trace(go.Scatter(
            x=series.index, y=series, name=symbol, mode="lines", line={"color": colors[symbol], "width": 2},
            hovertemplate=f"{symbol}: %{{y:.1f}}<extra></extra>",
        ))
    fig.add_hline(y=100, line={"color": AXIS, "width": 1})
    fig.update_layout(hovermode="x unified", yaxis_title="wartość (start = 100)")
    return _html(_layout(fig, height=420))


def correlation_chart(corr: pd.DataFrame) -> str:
    """Mapa cieplna korelacji dziennych stóp zwrotu w skali od -1 do 1."""
    fig = go.Figure(go.Heatmap(
        z=corr.values, x=list(corr.columns), y=list(corr.index), zmin=-1, zmax=1, colorscale=DIVERGING,
        text=corr.round(2).values, texttemplate="%{text:.2f}", textfont={"color": TEXT_PRIMARY},
        xgap=2, ygap=2, hovertemplate="%{y} / %{x}: %{z:.2f}<extra></extra>",
        colorbar={"thickness": 12, "outlinewidth": 0},
    ))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return _html(_layout(fig, height=60 * len(corr) + 80, legend=False))
