"""Wspólne typy i klient HTTP dla dostawców danych rynkowych."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol

import requests

USER_AGENT = "MarketAnalyzer/0.1"
TIMEOUT_SECONDS = 20


class ProviderError(Exception):
    """Dostawca danych nie zwrócił poprawnej odpowiedzi (błąd sieci, nieznany symbol, zmiana formatu)."""


@dataclass(frozen=True)
class Bar:
    """Dzienne notowanie OHLCV w postaci niezależnej od dostawcy."""

    trade_date: date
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
class InstrumentInfo:
    """Opis instrumentu pobrany od dostawcy: symbol, nazwa, waluta notowań i giełda."""

    symbol: str
    name: str
    currency: str
    exchange: str


class Provider(Protocol):
    """Kontrakt dostawcy danych: opis instrumentu i jego dzienne notowania od wskazanej daty."""

    name: str

    def describe(self, symbol: str) -> InstrumentInfo: ...

    def daily_bars(self, symbol: str, start: date) -> list[Bar]: ...


_session = requests.Session()
_session.headers["User-Agent"] = USER_AGENT


def get_json(url: str, params: dict | None = None):
    """Wykonuje zapytanie GET i zwraca zdekodowany JSON; rzuca `ProviderError` przy błędzie sieci lub HTTP."""
    try:
        response = _session.get(url, params=params, timeout=TIMEOUT_SECONDS)
    except requests.RequestException as exc:
        raise ProviderError(f"Błąd połączenia z {url}: {exc}") from exc
    if not response.ok:
        raise ProviderError(f"HTTP {response.status_code} z {url}: {response.text[:200]}")
    return response.json()
