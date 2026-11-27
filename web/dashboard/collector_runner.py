"""Uruchamianie collectora jako osobnego procesu z poziomu aplikacji WWW."""

import os
import re
import subprocess
import sys
from dataclasses import dataclass, field

from django.conf import settings
from django.utils import timezone
from market.models import FetchRun

TIMEOUT_SECONDS = 180
# Format linii logu collectora: data, godzina, poziom, nazwa loggera i treść po dwukropku.
LOG_LINE = re.compile(r"^\S+ \S+ (INFO|WARNING|ERROR) [\w.]+: (.*)$")


@dataclass
class RunResult:
    """Wynik uruchomienia collectora: powodzenie oraz komunikaty z logu w postaci (poziom, treść)."""

    ok: bool
    messages: list[tuple[str, str]] = field(default_factory=list)


def parse_log(output: str) -> list[tuple[str, str]]:
    """Wyciąga z wyjścia collectora komunikaty z poziomem logowania; pozostałe linie pomija."""
    return [(m.group(1), m.group(2)) for line in output.splitlines() if (m := LOG_LINE.match(line.strip()))]


def run_collector(*args: str) -> RunResult:
    """Uruchamia `python -m collector` z podanymi argumentami i czeka na zakończenie (najwyżej 3 minuty)."""
    # Argumenty idą listą, bez powłoki, więc symbol wpisany w formularzu nie może wstrzyknąć polecenia.
    command = [sys.executable, "-m", "collector", *args]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    started = timezone.now()
    try:
        process = subprocess.run(
            command, cwd=settings.REPO_ROOT, env=env, capture_output=True, text=True,
            encoding="utf-8", timeout=TIMEOUT_SECONDS,
        )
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
