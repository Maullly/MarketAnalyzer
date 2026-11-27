"""Stan zadania harmonogramu Windows, które uruchamia collector (patrz scripts/schedule.ps1)."""

import subprocess
import time

TASK_PATH = "\\MarketAnalyzer\\"
TASK_NAME = "Collector"
CACHE_SECONDS = 60
TIMEOUT_SECONDS = 10

_cache: tuple[float, bool | None] = (0.0, None)


def schedule_enabled() -> bool | None:
    """Czy zadanie harmonogramu istnieje i jest włączone; None, gdy nie da się tego sprawdzić (np. poza Windows)."""
    global _cache
    checked_at, enabled = _cache
    if time.monotonic() - checked_at < CACHE_SECONDS:
        return enabled
    _cache = (time.monotonic(), _query())
    return _cache[1]


def _query() -> bool | None:
    # Stan z PowerShella to nazwa wartości wyliczenia (Ready, Running, Disabled), niezależna od języka Windows,
    # w przeciwieństwie do wyniku schtasks.
    command = (
        f"(Get-ScheduledTask -TaskPath '{TASK_PATH}' -TaskName '{TASK_NAME}' -ErrorAction SilentlyContinue).State"
    )
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True, text=True, timeout=TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    state = result.stdout.strip()
    return bool(state) and state != "Disabled"
