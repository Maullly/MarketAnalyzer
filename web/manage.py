#!/usr/bin/env python
"""Narzędzie wiersza poleceń Django (runserver, migrate, test itd.)."""
import os
import sys


def main():
    """Uruchamia polecenie Django podane w argumentach wywołania."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "marketanalyzer.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Nie można zaimportować Django. Czy aktywowano środowisko .venv "
            "i zainstalowano zależności z requirements.txt?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
