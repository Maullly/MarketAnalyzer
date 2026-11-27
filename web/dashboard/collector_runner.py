"""Uruchamianie collectora jako osobnego procesu z poziomu aplikacji WWW."""

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field

from django.conf import settings
from django.utils import timezone
from market.models import FetchRun

TIMEOUT_SECONDS = 180
SEARCH_TIMEOUT_SECONDS = 20
# Format linii logu collectora: data, godzina, poziom, nazwa loggera i treść po dwukropku.
LOG_LINE = re.compile(r"^\S+ \S+ (INFO|WARNING|ERROR) ([\w.]+): (.*)$")
# Logger podsumowania pobierania; gdy jest w wyniku, zastępuje komunikaty INFO o pojedynczych instrumentach.
SUMMARY_LOGGER = "collector.summary"


@dataclass
class RunResult:
    """Wynik uruchomienia collectora: powodzenie oraz komunikaty z logu w postaci (poziom, treść)."""

    ok: bool
    messages: list[tuple[str, str]] = field(default_factory=list)


def parse_log(output: str) -> list[tuple[str, str]]:
    """Wyciąga z wyjścia collectora komunikaty (poziom, treść); przy podsumowaniu pomija zwykłe komunikaty INFO."""
    entries = [m.groups() for line in output.splitlines() if (m := LOG_LINE.match(line.strip()))]
    summary = any(name == SUMMARY_LOGGER for _, name, _ in entries)
    return [
        (level, text) for level, name, text in entries
        if not (summary and level == "INFO" and name != SUMMARY_LOGGER)
    ]


def _run(args: tuple[str, ...], timeout: int) -> subprocess.CompletedProcess:
    """Uruchamia `python -m collector` i czeka na zakończenie; rzuca `subprocess.TimeoutExpired` po `timeout` s."""
    # Argumenty idą listą, bez powłoki, więc tekst wpisany w formularzu nie może wstrzyknąć polecenia.
    command = [sys.executable, "-m", "collector", *args]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    return subprocess.run(
        command, cwd=settings.REPO_ROOT, env=env, capture_output=True, text=True, encoding="utf-8", timeout=timeout
    )


def run_collector(*args: str) -> RunResult:
    """Uruchamia `python -m collector` z podanymi argumentami i czeka na zakończenie (najwyżej 3 minuty)."""
    started = timezone.now()
    try:
        process = _run(args, TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        error = f"Collector nie zakończył pracy w {TIMEOUT_SECONDS} s."
        # Zabity proces nie zapisze wyniku, więc jego przebieg kończymy tutaj; zapisane notowania zostają.
        FetchRun.objects.filter(status=FetchRun.Status.RUNNING, started_at__gte=started).update(
            status=FetchRun.Status.ERROR, finished_at=timezone.now(), errors=f"Przerwano: {error}"
        )
        return RunResult(ok=False, messages=[("ERROR", error)])
    messages = parse_log(process.stderr + process.stdout)
    if process.returncode != 0 and not messages:
        messages = [("ERROR", f"Collector zakończył się kodem {process.returncode}.")]
    return RunResult(ok=process.returncode == 0, messages=messages)


def search_instruments(query: str, instrument_type: str) -> list[dict]:
    """Zwraca podpowiedzi z `python -m collector search`; rzuca `RuntimeError`, gdy wyszukiwanie zawiedzie."""
    try:
        process = _run(("search", query, "--type", instrument_type), SEARCH_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        raise RuntimeError("Wyszukiwarka nie odpowiedziała na czas.") from None
    if process.returncode != 0:
        messages = parse_log(process.stderr)
        raise RuntimeError(messages[-1][1] if messages else "Wyszukiwanie nie powiodło się.")
    return json.loads(process.stdout)
