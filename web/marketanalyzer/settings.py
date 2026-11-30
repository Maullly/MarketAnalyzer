"""
Ustawienia Django projektu MarketAnalyzer.

Sekret, tryb debug i dane dostępowe PostgreSQL pochodzą z pliku `.env` w katalogu głównym
repozytorium (lista zmiennych: README.md). Brak wymaganej wartości kończy start błędem
`ImproperlyConfigured`.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BASE_DIR.parent

# Plik .env leży w katalogu głównym, bo współdzieli go collector (ta sama baza danych).
load_dotenv(REPO_ROOT / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    """Zwraca wartość logiczną zmiennej środowiskowej (1/true/yes/on), a gdy jej brak - `default`."""
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_required(name: str) -> str:
    """Zwraca wartość zmiennej środowiskowej; rzuca `ImproperlyConfigured`, gdy jest pusta lub jej brak."""
    value = os.environ.get(name, "")
    if not value:
        raise ImproperlyConfigured(f"Ustaw {name} w pliku .env (patrz README.md).")
    return value


DEBUG = env_bool("DJANGO_DEBUG", default=False)

# Stały klucz zastępczy wolno użyć tylko w trybie debug, żeby świeży klon dało się uruchomić
# bez konfiguracji; poza nim brak klucza blokuje start.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or (
    "django-insecure-dev-only-key" if DEBUG else env_required("DJANGO_SECRET_KEY")
)

ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "market",
    "dashboard",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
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
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "dashboard.context_processors.alerts",
                "dashboard.context_processors.currency",
            ],
        },
    },
]

WSGI_APPLICATION = "marketanalyzer.wsgi.application"

# Hasło nie ma wartości domyślnej, żeby pomyłka w .env dawała czytelny błąd zamiast
# nieudanej próby logowania do bazy.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "marketanalyzer"),
        "USER": os.environ.get("POSTGRES_USER", "marketanalyzer"),
        "PASSWORD": env_required("POSTGRES_PASSWORD"),
        "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "pl"
TIME_ZONE = "Europe/Warsaw"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
