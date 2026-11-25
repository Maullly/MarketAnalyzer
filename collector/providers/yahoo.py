"""Dostawca notowań akcji: endpoint wykresów Yahoo Finance (bez klucza, nieoficjalny)."""

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from .base import Bar, InstrumentInfo, ProviderError, get_json

CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
# Yahoo podaje ceny jako liczby zmiennoprzecinkowe z szumem w dalszych cyfrach, a cztery miejsca
# wystarczają dla notowań akcji.
PRICE_STEP = Decimal("0.0001")
FIELDS = ("open", "high", "low", "close", "volume")


class YahooProvider:
    """Notowania dzienne akcji w zapisie Yahoo, np. AAPL, CDR.WA (GPW); dzień liczony w strefie giełdy."""

    name = "yahoo"

    def describe(self, symbol: str) -> InstrumentInfo:
        try:
            meta = self._chart(symbol, {"range": "5d"})["meta"]
        except ProviderError as exc:
            raise ProviderError(
                f"Yahoo Finance nie zna symbolu {symbol}. Sprawdź zapis, np. AAPL albo CDR.WA dla GPW."
            ) from exc
        return InstrumentInfo(
            symbol=meta["symbol"],
            name=meta.get("longName") or meta.get("shortName") or meta["symbol"],
            currency=meta["currency"],
            exchange=meta.get("fullExchangeName") or meta.get("exchangeName", ""),
        )

    def daily_bars(self, symbol: str, start: date) -> list[Bar]:
        # Dzień zapasu, bo sesja giełdy na wschód od Greenwich zaczyna się w UTC jeszcze poprzedniego dnia.
        period_start = datetime.combine(start - timedelta(days=1), time.min, tzinfo=UTC)
        result = self._chart(
            symbol, {"period1": int(period_start.timestamp()), "period2": int(datetime.now(UTC).timestamp())}
        )
        return [bar for bar in parse_chart(result) if bar.trade_date >= start]

    def _chart(self, symbol: str, params: dict) -> dict:
        data = get_json(CHART_URL.format(symbol=symbol), {"interval": "1d", **params})
        chart = data.get("chart") or {}
        if chart.get("error") or not chart.get("result"):
            raise ProviderError(f"Yahoo nie zwrócił danych dla {symbol}: {chart.get('error')}")
        return chart["result"][0]


def parse_chart(result: dict) -> list[Bar]:
    """Zamienia wynik endpointu wykresów Yahoo na notowania, pomijając dni z brakującymi wartościami."""
    tz = ZoneInfo(result["meta"]["exchangeTimezoneName"])
    quote = result["indicators"]["quote"][0]
    bars = []
    for i, timestamp in enumerate(result.get("timestamp") or []):
        values = [quote[field][i] for field in FIELDS]
        if any(v is None for v in values):
            continue
        open_, high, low, close, volume = (Decimal(repr(v)) for v in values)
        bars.append(
            Bar(
                trade_date=datetime.fromtimestamp(timestamp, tz=tz).date(),
                open=open_.quantize(PRICE_STEP),
                high=high.quantize(PRICE_STEP),
                low=low.quantize(PRICE_STEP),
                close=close.quantize(PRICE_STEP),
                volume=volume,
            )
        )
    return bars
