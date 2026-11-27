"""Logika collectora: dodawanie instrumentów, pobieranie i zapis notowań, alerty. Wymaga zainicjalizowanego Django."""

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from django.db.models import Max
from django.utils import timezone
from market.models import Alert, Instrument, IntradayQuote, Quote, format_number

from .providers import PROVIDERS, Provider

DAILY, HOURLY = "1d", "1h"
INTERVALS = (DAILY, HOURLY)
DEFAULT_HISTORY_DAYS = 365
# Świec godzinowych jest ok. 24 razy więcej niż dziennych, a 60 dni wystarcza na najdłuższy okres
# wykresu godzinowego razem z rozbiegiem wskaźników.
DEFAULT_HOURLY_HISTORY_DAYS = 60
QUOTE_FIELDS = ["open", "high", "low", "close", "volume", "source", "fetched_at"]

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CollectResult:
    """Wynik pobrania notowań jednego instrumentu w jednym interwale; `start` to dzień albo chwila początku."""

    start: date | datetime
    saved: int
    skipped: int


def provider_for(instrument_type: str) -> Provider:
    """Zwraca dostawcę danych dla typu instrumentu; rzuca `ValueError` dla nieobsługiwanego typu."""
    try:
        return PROVIDERS[instrument_type]
    except KeyError:
        raise ValueError(f"Brak dostawcy danych dla typu {instrument_type!r}") from None


def add_instrument(symbol: str, instrument_type: str, name: str | None = None) -> Instrument:
    """Tworzy instrument na podstawie opisu od dostawcy; rzuca `ValueError`, gdy już istnieje."""
    info = provider_for(instrument_type).describe(symbol)
    if Instrument.objects.filter(symbol=info.symbol, instrument_type=instrument_type).exists():
        raise ValueError(f"Instrument {info.symbol} ({instrument_type}) już istnieje")
    return Instrument.objects.create(
        symbol=info.symbol,
        name=name or info.name,
        instrument_type=instrument_type,
        currency=info.currency,
        exchange=info.exchange,
    )


def resolve_start(instrument: Instrument, days: int | None) -> date:
    """Zwraca datę, od której pobrać notowania: z `days` wstecz, od ostatniego zapisanego dnia albo rok wstecz."""
    today = timezone.localdate()
    if days is not None:
        return today - timedelta(days=days)
    last = instrument.quotes.aggregate(last=Max("trade_date"))["last"]
    # Ostatni zapisany dzień pobieramy ponownie, bo mógł zostać zapisany w trakcie sesji.
    return last or today - timedelta(days=DEFAULT_HISTORY_DAYS)


def resolve_hourly_start(instrument: Instrument, days: int | None) -> datetime:
    """Zwraca chwilę, od której pobrać świece godzinowe: z `days` wstecz, od ostatniej zapisanej albo 60 dni."""
    now = timezone.now()
    if days is not None:
        return now - timedelta(days=days)
    last = instrument.intraday_quotes.aggregate(last=Max("timestamp"))["last"]
    # Ostatnią świecę pobieramy ponownie, bo mogła zostać zapisana przed swoim zamknięciem.
    return last or now - timedelta(days=DEFAULT_HOURLY_HISTORY_DAYS)


def collect(instrument: Instrument, days: int | None = None, interval: str = DAILY) -> CollectResult:
    """Pobiera notowania instrumentu w interwale `1d` albo `1h` i zapisuje je.

    Istniejące notowania nadpisuje, niespójne pomija; nieznany interwał daje `ValueError`.
    """
    provider = provider_for(instrument.instrument_type)
    if interval == HOURLY:
        start = resolve_hourly_start(instrument, days)
        bars = provider.hourly_bars(instrument.symbol, start)
        model, time_field = IntradayQuote, "timestamp"
    elif interval == DAILY:
        start = resolve_start(instrument, days)
        bars = provider.daily_bars(instrument.symbol, start)
        model, time_field = Quote, "trade_date"
    else:
        raise ValueError(f"Nieobsługiwany interwał {interval!r}")

    valid = [bar for bar in bars if bar.is_consistent()]
    for bar in bars:
        if not bar.is_consistent():
            log.warning("%s %s: pominięto niespójne notowanie %s", instrument.symbol, getattr(bar, time_field), bar)

    quotes = [
        model(
            instrument=instrument,
            open=bar.open,
            high=bar.high,
            low=bar.low,
            close=bar.close,
            volume=bar.volume,
            source=provider.name,
            **{time_field: getattr(bar, time_field)},
        )
        for bar in valid
    ]
    model.objects.bulk_create(
        quotes,
        update_conflicts=True,
        unique_fields=["instrument", time_field],
        update_fields=QUOTE_FIELDS,
    )
    return CollectResult(start=start, saved=len(quotes), skipped=len(bars) - len(valid))


def check_alerts(instruments) -> list[Alert]:
    """Sprawdza oczekujące alerty podanych instrumentów i wyzwala te, których warunek jest spełniony."""
    triggered = []
    pending = Alert.objects.filter(instrument__in=instruments, triggered_at__isnull=True).select_related("instrument")
    for alert in pending:
        value = alert.current_value()
        if alert.is_met(value):
            alert.trigger(value)
            triggered.append(alert)
    return triggered


def describe_value(alert: Alert) -> str:
    """Zwraca wartość z chwili wyzwolenia alertu do komunikatu: cenę z walutą albo zmianę w procentach."""
    if alert.is_price:
        return f"{format_number(alert.triggered_value)} {alert.instrument.currency}"
    return f"{alert.triggered_value:+.2f}%"
