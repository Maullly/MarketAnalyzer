"""Dostawca notowań akcji: endpoint wykresów Yahoo Finance (bez klucza, nieoficjalny)."""

from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from .base import Bar, InstrumentInfo, IntradayBar, ProviderError, SearchHit, get_json

CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
SEARCH_URL = "https://query1.finance.yahoo.com/v1/finance/search"
# Typy Yahoo obsługiwane przez aplikację: ETF pasuje do akcji i do indeksów (fundusz odwzorowujący indeks),
# a kryptowaluta jest wskazówką pary Binance.
SEARCH_TYPES = {
    "EQUITY": ("stock",), "ETF": ("stock", "index"), "INDEX": ("index",), "CRYPTOCURRENCY": ("crypto",),
}
# Yahoo podaje ceny jako liczby zmiennoprzecinkowe z szumem w dalszych cyfrach, a cztery miejsca
# wystarczają dla notowań akcji.
PRICE_STEP = Decimal("0.0001")
FIELDS = ("open", "high", "low", "close", "volume")
# Yahoo odrzuca zapytania o świece godzinowe sprzed ponad 730 dni; dzień zapasu na różnicę zegarów.
HOURLY_HISTORY_LIMIT = timedelta(days=729)
HOUR_SECONDS = 3600


class YahooProvider:
    """Notowania dzienne i godzinowe akcji w zapisie Yahoo, np. AAPL, CDR.WA (GPW); dzień w strefie giełdy."""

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
        result = self._chart(symbol, self._period(period_start))
        return [bar for bar in parse_chart(result) if bar.trade_date >= start]

    def hourly_bars(self, symbol: str, start: datetime) -> list[IntradayBar]:
        start = max(start, datetime.now(UTC) - HOURLY_HISTORY_LIMIT)
        result = self._chart(symbol, self._period(start), interval="1h")
        return [bar for bar in parse_hourly_chart(result) if bar.timestamp >= start]

    def search(self, query: str, limit: int = 20) -> list[SearchHit]:
        """Wyszukuje instrumenty po nazwie albo symbolu; kryptowaluty mają symbol Yahoo, np. BTC-USD."""
        data = get_json(SEARCH_URL, {"q": query, "quotesCount": limit, "newsCount": 0, "listsCount": 0})
        return parse_search(data)

    @staticmethod
    def _period(start: datetime) -> dict:
        return {"period1": int(start.timestamp()), "period2": int(datetime.now(UTC).timestamp())}

    def _chart(self, symbol: str, params: dict, interval: str = "1d") -> dict:
        data = get_json(CHART_URL.format(symbol=symbol), {"interval": interval, **params})
        chart = data.get("chart") or {}
        if chart.get("error") or not chart.get("result"):
            raise ProviderError(f"Yahoo nie zwrócił danych dla {symbol}: {chart.get('error')}")
        return chart["result"][0]


def _rows(result: dict):
    """Zwraca pary (znacznik czasu, wartości OHLCV) z wyniku Yahoo, pomijając świece z brakującymi wartościami."""
    quote = result["indicators"]["quote"][0]
    for i, timestamp in enumerate(result.get("timestamp") or []):
        values = [quote[field][i] for field in FIELDS]
        if any(v is None for v in values):
            continue
        open_, high, low, close, volume = (Decimal(repr(v)) for v in values)
        yield timestamp, {
            "open": open_.quantize(PRICE_STEP),
            "high": high.quantize(PRICE_STEP),
            "low": low.quantize(PRICE_STEP),
            "close": close.quantize(PRICE_STEP),
            "volume": volume,
        }


def parse_chart(result: dict) -> list[Bar]:
    """Zamienia wynik endpointu wykresów Yahoo na notowania, pomijając dni z brakującymi wartościami."""
    tz = ZoneInfo(result["meta"]["exchangeTimezoneName"])
    return [Bar(trade_date=datetime.fromtimestamp(ts, tz=tz).date(), **values) for ts, values in _rows(result)]


def parse_hourly_chart(result: dict) -> list[IntradayBar]:
    """Zamienia świece godzinowe Yahoo na notowania w UTC; punkt spoza siatki pełnych świec jest pomijany."""
    rows = list(_rows(result))
    if not rows:
        return []
    # Yahoo dokleja na końcu punkt z bieżącą ceną (np. 9:43 albo 16:00 na zamknięciu sesji), który nie
    # jest świecą godzinową. Świece sesji zaczynają się w tej samej minucie godziny, np. 9:30 w Nowym Jorku.
    grid, _ = Counter(ts % HOUR_SECONDS for ts, _ in rows).most_common(1)[0]
    return [
        IntradayBar(timestamp=datetime.fromtimestamp(ts, tz=UTC), **values)
        for ts, values in rows
        if ts % HOUR_SECONDS == grid
    ]


def parse_search(data: dict) -> list[SearchHit]:
    """Zamienia odpowiedź wyszukiwarki Yahoo na wyniki obsługiwanych typów; nazwa pełna, gdy jest dostępna."""
    hits = []
    for quote in data.get("quotes") or []:
        instrument_types = SEARCH_TYPES.get(quote.get("quoteType"))
        if not instrument_types or not quote.get("symbol"):
            continue
        name = quote.get("longname") or quote.get("shortname") or quote["symbol"]
        hits.append(SearchHit(quote["symbol"], name.strip(), instrument_types, quote.get("exchDisp") or ""))
    return hits
