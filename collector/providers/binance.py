"""Dostawca notowań kryptowalut: publiczne API Binance (bez klucza)."""

from datetime import UTC, date, datetime, time
from decimal import Decimal

from .base import Bar, InstrumentInfo, ProviderError, get_json

BASE_URL = "https://api.binance.com/api/v3"
MAX_LIMIT = 1000
DAY_MS = 24 * 60 * 60 * 1000


class BinanceProvider:
    """Notowania dzienne par handlowych Binance, np. BTCUSDT; dzień liczony w UTC."""

    name = "binance"

    def describe(self, symbol: str) -> InstrumentInfo:
        try:
            pair = get_json(f"{BASE_URL}/exchangeInfo", {"symbol": symbol.upper()})["symbols"][0]
        except (ProviderError, KeyError, IndexError) as exc:
            raise ProviderError(
                f"Binance nie zna pary {symbol}. Podaj parę z walutą notowania, np. BTCUSDT albo ETHUSDT."
            ) from exc
        return InstrumentInfo(
            symbol=pair["symbol"],
            name=f"{pair['baseAsset']}/{pair['quoteAsset']}",
            currency=pair["quoteAsset"],
            exchange="Binance",
        )

    def daily_bars(self, symbol: str, start: date) -> list[Bar]:
        start_ms = int(datetime.combine(start, time.min, tzinfo=UTC).timestamp() * 1000)
        bars: list[Bar] = []
        while True:
            rows = get_json(
                f"{BASE_URL}/klines",
                {"symbol": symbol.upper(), "interval": "1d", "startTime": start_ms, "limit": MAX_LIMIT},
            )
            bars.extend(parse_klines(rows))
            if len(rows) < MAX_LIMIT:
                return bars
            start_ms = rows[-1][0] + DAY_MS


def parse_klines(rows: list[list]) -> list[Bar]:
    """Zamienia odpowiedź Binance (lista świec w kolejności: czas otwarcia, O, H, L, C, wolumen, ...) na notowania."""
    return [
        Bar(
            trade_date=datetime.fromtimestamp(row[0] / 1000, tz=UTC).date(),
            open=Decimal(row[1]),
            high=Decimal(row[2]),
            low=Decimal(row[3]),
            close=Decimal(row[4]),
            volume=Decimal(row[5]),
        )
        for row in rows
    ]
