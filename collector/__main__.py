"""Wiersz poleceń collectora: `python -m collector <polecenie>`, uruchamiany z katalogu głównego repozytorium."""

import argparse
import json
import logging
import sys
from pathlib import Path

from . import django_setup
from .providers import ProviderError

# Format jest kontraktem: aplikacja WWW odczytuje z niego poziom i treść komunikatów.
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

log = logging.getLogger("collector")
# Osobny logger podsumowania, po którym aplikacja WWW rozpoznaje linię zastępującą komunikaty o instrumentach.
summary_log = logging.getLogger("collector.summary")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m collector", description="Pobieranie notowań do PostgreSQL.")
    parser.add_argument("--log-file", help="dopisuj log także do pliku (np. przy uruchamianiu z harmonogramu)")
    commands = parser.add_subparsers(dest="command", required=True)

    add = commands.add_parser("add", help="dodaj instrument (nazwa, waluta i giełda z API)")
    add.add_argument("symbol", help="symbol dostawcy, np. AAPL, CDR.WA, BTCUSDT, ^GSPC")
    add.add_argument("--type", required=True, choices=["stock", "crypto", "index"], dest="instrument_type")
    add.add_argument("--name", help="własna nazwa zamiast nazwy z API")
    add.add_argument("--display-name", help="krótka nazwa do wyświetlania (domyślnie wyliczana z nazwy)")

    fetch = commands.add_parser("fetch", help="pobierz notowania aktywnych instrumentów")
    fetch.add_argument("--symbol", nargs="+", help="tylko wskazane symbole")
    fetch.add_argument("--days", type=int, help="pobierz ostatnie N dni zamiast od ostatniego zapisanego")
    fetch.add_argument(
        "--interval", nargs="+", choices=["1d", "1h"], default=["1d", "1h"],
        help="notowania dzienne (1d), godzinowe (1h) albo oba (domyślnie)",
    )
    fetch.add_argument(
        "--trigger", choices=["schedule", "web", "cli"], default="cli",
        help="kto uruchamia pobranie (zapisywane w historii pobrań)",
    )

    commands.add_parser("list", help="pokaż instrumenty i liczbę notowań dziennych i godzinowych")

    search = commands.add_parser("search", help="wyszukaj instrumenty po nazwie albo symbolu (wynik JSON)")
    search.add_argument("query", help="np. orlen, apple, bitcoin, SOLUSDT")
    search.add_argument("--type", required=True, choices=["stock", "crypto", "index"], dest="instrument_type")
    return parser


def cmd_add(args) -> int:
    from .service import add_instrument

    instrument = add_instrument(args.symbol, args.instrument_type, args.name, args.display_name)
    log.info("Dodano %s - %s [%s, %s]", instrument.title, instrument.name, instrument.currency, instrument.exchange)
    return 0


def cmd_fetch(args) -> int:
    from market.models import FetchRun, Instrument

    from django.utils import timezone

    from .service import HOURLY, check_alerts, collect, describe_value

    instruments = Instrument.objects.filter(is_active=True)
    if args.symbol:
        instruments = instruments.filter(symbol__in=args.symbol)
    if not instruments:
        log.warning("Brak aktywnych instrumentów do pobrania. Dodaj je poleceniem: python -m collector add")
        return 1

    run = FetchRun.objects.create(trigger=args.trigger)
    errors: list[str] = []
    try:
        for instrument in instruments:
            failed = False
            for interval in args.interval:
                # Błąd jednego instrumentu albo interwału nie przerywa pobierania pozostałych.
                try:
                    result = collect(instrument, args.days, interval)
                except ProviderError as exc:
                    failed = True
                    errors.append(f"{instrument.title} {interval}: {exc}")
                    log.error("%s %s: %s", instrument.title, interval, exc)
                    continue
                run.quotes_saved += result.saved
                start = result.start
                if interval == HOURLY:
                    start = timezone.localtime(start).strftime("%Y-%m-%d %H:%M")
                log.info(
                    "%s %s: od %s zapisano notowań: %d, pominięto niespójnych: %d",
                    instrument.symbol, interval, start, result.saved, result.skipped,
                )
            if failed:
                run.instruments_failed += 1
            else:
                run.instruments_ok += 1
    except Exception as exc:
        # Nieoczekiwany błąd (np. utrata połączenia z bazą) też kończy przebieg w historii, a nie zostawia go w toku.
        run.instruments_failed += 1
        errors.append(f"Przerwano: {exc}")
        run.finish(errors)
        raise
    run.finish(errors)
    rates_failed = _fetch_rates()
    total = run.instruments_ok + run.instruments_failed
    failed = f", z błędem: {run.instruments_failed}" if run.instruments_failed else ""
    summary_log.info(
        "Pobrano notowania instrumentów: %d z %d, zapisano notowań: %d%s",
        run.instruments_ok, total, run.quotes_saved, failed,
    )
    for alert in check_alerts(instruments):
        log.warning("Alert %s: %s (obecnie %s)", alert.instrument.title, alert.describe(), describe_value(alert))
    return 1 if run.instruments_failed or rates_failed else 0


def _fetch_rates() -> bool:
    """Pobiera kursy NBP potrzebne do przeliczania walut; zwraca True, gdy któraś waluta zawiodła."""
    from .service import collect_rates, rate_currencies

    failed = False
    for currency in rate_currencies():
        # Brak kursu nie psuje pobranych notowań, więc nie wpływa na wynik przebiegu w historii pobrań.
        try:
            result = collect_rates(currency)
        except ProviderError as exc:
            failed = True
            log.error("Kursy NBP %s: %s", currency, exc)
            continue
        log.info("Kursy NBP %s: od %s zapisano kursów: %d", currency, result.start, result.saved)
    return failed


def cmd_list(args) -> int:
    from django.db.models import Count, Max
    from market.models import Instrument

    instruments = Instrument.objects.annotate(count=Count("quotes"), last=Max("quotes__trade_date")).order_by("symbol")
    for i in instruments:
        status = "" if i.is_active else " (nieaktywny)"
        hourly = i.intraday_quotes.count()
        print(
            f"{i.symbol:<12} {i.instrument_type:<7} {i.currency:<5} notowań: {i.count:>5}, ostatnie: {i.last}, "
            f"godzinowych: {hourly:>5}{status}"
        )
    return 0


def cmd_search(args) -> int:
    from .search import search

    print(json.dumps([s.as_dict() for s in search(args.query, args.instrument_type)], ensure_ascii=False))
    return 0


def configure_logging(log_file: str | None) -> None:
    """Kieruje log na standardowe wyjście błędów i opcjonalnie do pliku (katalog tworzony w razie potrzeby)."""
    handlers: list[logging.Handler] = []
    # Przy uruchomieniu przez pythonw (bez konsoli) strumień błędów nie istnieje.
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    if log_file:
        path = Path(log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(path, encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT, handlers=handlers, force=True)


def main(argv: list[str] | None = None) -> int:
    """Uruchamia polecenie collectora i zwraca kod wyjścia (0 - sukces, 1 - błąd)."""
    args = build_parser().parse_args(argv)
    configure_logging(args.log_file)
    # Znaczniki przebiegu tylko w logu z pliku, żeby nie trafiały do komunikatów na stronie WWW.
    if args.log_file:
        log.info("=== start: %s", args.command)
    handlers = {"add": cmd_add, "fetch": cmd_fetch, "list": cmd_list, "search": cmd_search}
    try:
        # Wyszukiwanie nie korzysta z bazy, a bez startu Django podpowiedzi w formularzu pojawiają się szybciej.
        if args.command == "search":
            django_setup.add_web_to_path()
        else:
            django_setup.setup()
        code = handlers[args.command](args)
    except (ProviderError, ValueError) as exc:
        log.error("%s", exc)
        code = 1
    except Exception:
        # Przy uruchomieniu z harmonogramu nie ma konsoli, więc nieoczekiwany błąd musi trafić do logu.
        log.exception("Nieoczekiwany błąd collectora")
        code = 1
    if args.log_file:
        log.info("=== koniec: kod wyjścia %d", code)
    return code


if __name__ == "__main__":
    sys.exit(main())
