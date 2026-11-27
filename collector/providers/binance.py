"""Dostawca notowań kryptowalut: publiczne API Binance (bez klucza)."""

import json
from datetime import UTC, date, datetime, time
from decimal import Decimal

from .base import Bar, InstrumentInfo, IntradayBar, ProviderError, get_json

BASE_URL = "https://api.binance.com/api/v3"
MAX_LIMIT = 1000
HOUR_MS = 60 * 60 * 1000
DAY_MS = 24 * HOUR_MS


class BinanceProvider:
    """Notowania dzienne i godzinowe par handlowych Binance, np. BTCUSDT; dzień liczony w UTC."""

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

    def existing_pairs(self, symbols: list[str]) -> set[str]:
        """Zwraca te z podanych par, którymi Binance obecnie handluje."""
        if not symbols:
            return set()
        try:
            data = get_json(f"{BASE_URL}/exchangeInfo", {"symbols": json.dumps(symbols, separators=(",", ":"))})
        except ProviderError:
            # Binance odrzuca całe zapytanie, gdy choć jednej pary nie zna, więc sprawdzamy je wtedy pojedynczo.
            return {s for s in symbols if len(symbols) > 1 and self.existing_pairs([s])}
        return {pair["symbol"] for pair in data.get("symbols", []) if pair.get("status") == "TRADING"}

    def daily_bars(self, symbol: str, start: date) -> list[Bar]:
        start_ms = int(datetime.combine(start, time.min, tzinfo=UTC).timestamp() * 1000)
        return parse_klines(self._klines(symbol, "1d", DAY_MS, start_ms))

    def hourly_bars(self, symbol: str, start: datetime) -> list[IntradayBar]:
        return parse_hourly_klines(self._klines(symbol, "1h", HOUR_MS, int(start.timestamp() * 1000)))

    def _klines(self, symbol: str, interval: str, step_ms: int, start_ms: int) -> list[list]:
        rows: list[list] = []
        while True:
            page = get_json(
                f"{BASE_URL}/klines",
                {"symbol": symbol.upper(), "interval": interval, "startTime": start_ms, "limit": MAX_LIMIT},
            )
            rows.extend(page)
            if len(page) < MAX_LIMIT:
                return rows
            start_ms = page[-1][0] + step_ms


def _ohlcv(row: list) -> dict:
    return {
        "open": Decimal(row[1]),
        "high": Decimal(row[2]),
        "low": Decimal(row[3]),
        "close": Decimal(row[4]),
        "volume": Decimal(row[5]),
    }


def _opened_at(row: list) -> datetime:
    return datetime.fromtimestamp(row[0] / 1000, tz=UTC)


def parse_klines(rows: list[list]) -> list[Bar]:
    """Zamienia odpowiedź Binance (lista świec w kolejności: czas otwarcia, O, H, L, C, wolumen, ...) na notowania."""
    return [Bar(trade_date=_opened_at(row).date(), **_ohlcv(row)) for row in rows]


def parse_hourly_klines(rows: list[list]) -> list[IntradayBar]:
    """Zamienia świece godzinowe Binance na notowania z początkiem świecy w UTC."""
    return [IntradayBar(timestamp=_opened_at(row), **_ohlcv(row)) for row in rows]
