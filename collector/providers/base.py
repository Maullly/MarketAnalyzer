"""Wspólne typy i klient HTTP dla dostawców danych rynkowych."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Protocol

import requests

USER_AGENT = "MarketAnalyzer/0.1"
TIMEOUT_SECONDS = 20


class ProviderError(Exception):
    """Dostawca danych nie zwrócił poprawnej odpowiedzi (błąd sieci, nieznany symbol, zmiana formatu)."""


class _OhlcvCheck:
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal

    def is_consistent(self) -> bool:
        """Zwraca True, gdy notowanie spełnia te same warunki co ograniczenia tabeli notowań w bazie."""
        return (
            self.low >= 0
            and self.volume >= 0
            and self.low <= self.open <= self.high
            and self.low <= self.close <= self.high
        )


@dataclass(frozen=True)
class Bar(_OhlcvCheck):
    """Dzienne notowanie OHLCV w postaci niezależnej od dostawcy."""

    trade_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


@dataclass(frozen=True)
class IntradayBar(_OhlcvCheck):
    """Notowanie godzinowe OHLCV; `timestamp` to początek świecy jako czas ze strefą UTC."""

    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


@dataclass(frozen=True)
class InstrumentInfo:
    """Opis instrumentu pobrany od dostawcy: symbol, nazwa, waluta notowań i giełda."""

    symbol: str
    name: str
    currency: str
    exchange: str


@dataclass(frozen=True)
class SearchHit:
    """Wynik wyszukiwania: symbol dostawcy, nazwa, pasujące typy instrumentu (`stock`, `index`, `crypto`) i giełda."""

    symbol: str
    name: str
    instrument_types: tuple[str, ...]
    exchange: str


class Provider(Protocol):
    """Kontrakt dostawcy danych: opis instrumentu oraz jego notowania dzienne i godzinowe od wskazanej chwili."""

    name: str

    def describe(self, symbol: str) -> InstrumentInfo: ...

    def daily_bars(self, symbol: str, start: date) -> list[Bar]: ...

    def hourly_bars(self, symbol: str, start: datetime) -> list[IntradayBar]: ...


_session = requests.Session()
_session.headers["User-Agent"] = USER_AGENT


def get_json(url: str, params: dict | None = None):
    """Wykonuje zapytanie GET i zwraca zdekodowany JSON; rzuca `ProviderError` przy błędzie sieci, HTTP lub formatu."""
    try:
        response = _session.get(url, params=params, timeout=TIMEOUT_SECONDS)
    except requests.RequestException as exc:
        raise ProviderError(f"Błąd połączenia z {url}: {exc}") from exc
    if not response.ok:
        raise ProviderError(f"HTTP {response.status_code} z {url}: {response.text[:200]}")
    try:
        return response.json()
    except ValueError as exc:
        raise ProviderError(f"Odpowiedź z {url} nie jest w formacie JSON: {response.text[:200]}") from exc
