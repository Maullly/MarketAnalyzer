"""Logika collectora: dodawanie instrumentów oraz pobieranie i zapis notowań. Wymaga zainicjalizowanego Django."""

import logging
from dataclasses import dataclass
from datetime import date, timedelta

from django.db.models import Max
from django.utils import timezone
from market.models import Instrument, Quote

from .providers import PROVIDERS, Provider

DEFAULT_HISTORY_DAYS = 365
QUOTE_FIELDS = ["open", "high", "low", "close", "volume", "source", "fetched_at"]

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CollectResult:
    """Wynik pobrania notowań jednego instrumentu."""

    start: date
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


def collect(instrument: Instrument, days: int | None = None) -> CollectResult:
    """Pobiera notowania instrumentu i zapisuje je; istniejące dni nadpisuje, niespójne pomija."""
    provider = provider_for(instrument.instrument_type)
    start = resolve_start(instrument, days)
    bars = provider.daily_bars(instrument.symbol, start)

    valid = [bar for bar in bars if bar.is_consistent()]
    for bar in bars:
        if not bar.is_consistent():
            log.warning("%s %s: pominięto niespójne notowanie %s", instrument.symbol, bar.trade_date, bar)

    quotes = [
        Quote(
            instrument=instrument,
            trade_date=bar.trade_date,
            open=bar.open,
            high=bar.high,
            low=bar.low,
            close=bar.close,
            volume=bar.volume,
            source=provider.name,
        )
        for bar in valid
    ]
    Quote.objects.bulk_create(
        quotes,
        update_conflicts=True,
        unique_fields=["instrument", "trade_date"],
        update_fields=QUOTE_FIELDS,
    )
    return CollectResult(start=start, saved=len(quotes), skipped=len(bars) - len(valid))
