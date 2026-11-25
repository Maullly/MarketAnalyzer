"""Inicjalizacja Django dla collectora, żeby korzystał z modeli aplikacji `market` przez ORM."""

import os
import sys
from pathlib import Path

import django

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


def setup() -> None:
    """Dodaje katalog `web` do ścieżki importu i ładuje ustawienia projektu; kolejne wywołania nic nie zmieniają."""
    if str(WEB_DIR) not in sys.path:
        sys.path.insert(0, str(WEB_DIR))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "marketanalyzer.settings")
    django.setup()
