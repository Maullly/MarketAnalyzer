"""Wiersz poleceń collectora: `python -m collector <polecenie>`, uruchamiany z katalogu głównego repozytorium."""

import argparse
import logging
import sys

from . import django_setup
from .providers import ProviderError

log = logging.getLogger("collector")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m collector", description="Pobieranie notowań do PostgreSQL.")
    commands = parser.add_subparsers(dest="command", required=True)

    add = commands.add_parser("add", help="dodaj instrument (nazwa, waluta i giełda z API)")
    add.add_argument("symbol", help="symbol dostawcy, np. AAPL, CDR.WA, BTCUSDT")
    add.add_argument("--type", required=True, choices=["stock", "crypto"], dest="instrument_type")
    add.add_argument("--name", help="własna nazwa zamiast nazwy z API")

    fetch = commands.add_parser("fetch", help="pobierz notowania aktywnych instrumentów")
    fetch.add_argument("--symbol", nargs="+", help="tylko wskazane symbole")
    fetch.add_argument("--days", type=int, help="pobierz ostatnie N dni zamiast od ostatniego zapisanego")

    commands.add_parser("list", help="pokaż instrumenty i liczbę notowań")
    return parser


def cmd_add(args) -> int:
    from .service import add_instrument

    instrument = add_instrument(args.symbol, args.instrument_type, args.name)
    log.info("Dodano %s - %s [%s, %s]", instrument.symbol, instrument.name, instrument.currency, instrument.exchange)
    return 0


def cmd_fetch(args) -> int:
    from market.models import Instrument

    from .service import collect

    instruments = Instrument.objects.filter(is_active=True)
    if args.symbol:
        instruments = instruments.filter(symbol__in=args.symbol)
    if not instruments:
        log.warning("Brak aktywnych instrumentów do pobrania. Dodaj je poleceniem: python -m collector add")
        return 1

    failures = 0
    for instrument in instruments:
        # Błąd jednego instrumentu nie przerywa pobierania pozostałych.
        try:
            result = collect(instrument, args.days)
        except ProviderError as exc:
            failures += 1
            log.error("%s: %s", instrument.symbol, exc)
            continue
        log.info(
            "%s: od %s zapisano notowań: %d, pominięto niespójnych: %d",
            instrument.symbol, result.start, result.saved, result.skipped,
        )
    return 1 if failures else 0


def cmd_list(args) -> int:
    from django.db.models import Count, Max
    from market.models import Instrument

    instruments = Instrument.objects.annotate(count=Count("quotes"), last=Max("quotes__trade_date")).order_by("symbol")
    for i in instruments:
        status = "" if i.is_active else " (nieaktywny)"
        print(f"{i.symbol:<12} {i.instrument_type:<7} {i.currency:<5} notowań: {i.count:>5}, ostatnie: {i.last}{status}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Uruchamia polecenie collectora i zwraca kod wyjścia (0 - sukces, 1 - błąd)."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    django_setup.setup()
    handlers = {"add": cmd_add, "fetch": cmd_fetch, "list": cmd_list}
    try:
        return handlers[args.command](args)
    except (ProviderError, ValueError) as exc:
        log.error("%s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
