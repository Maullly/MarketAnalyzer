"""
Ustawienia Django dla projektu MarketAnalyzer.

Konfiguracja wrażliwa (sekret, tryb debug, docelowo dane PostgreSQL) jest
czytana ze zmiennych środowiskowych / pliku `.env` w katalogu głównym repo.
Wzór pliku: `.env.example`.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

# web/  (katalog z manage.py)
BASE_DIR = Path(__file__).resolve().parent.parent
# katalog główny repozytorium (tam leży .env)
REPO_ROOT = BASE_DIR.parent

load_dotenv(REPO_ROOT / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


DEBUG = env_bool("DJANGO_DEBUG", default=False)

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Ustaw DJANGO_SECRET_KEY w pliku .env (patrz .env.example).")
    SECRET_KEY = "django-insecure-dev-only-key"

ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",") if h.strip()]


# Aplikacje
# admin/auth/sessions/messages zostaną włączone razem z konfiguracją PostgreSQL
# (wymagają bazy danych).

INSTALLED_APPS = [
    "django.contrib.staticfiles",
    "dashboard",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "marketanalyzer.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
            ],
        },
    },
]

WSGI_APPLICATION = "marketanalyzer.wsgi.application"


# Baza danych
# Docelowo PostgreSQL - konfiguracja w kolejnym etapie projektu.
# Do tego czasu brak bazy (szkielet nie korzysta z modeli).

DATABASES = {}


# Internacjonalizacja

LANGUAGE_CODE = "pl"
TIME_ZONE = "Europe/Warsaw"
USE_I18N = True
USE_TZ = True


# Pliki statyczne

STATIC_URL = "static/"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
