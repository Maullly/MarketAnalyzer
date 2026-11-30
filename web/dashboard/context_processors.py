"""Dane wspólne dla wszystkich stron dashboardu."""

from market.models import DISPLAY_CURRENCIES, Alert

CURRENCY_SESSION_KEY = "display_currency"


def display_currency(request) -> str | None:
    """Zwraca walutę wybraną do wyświetlania kwot albo None, gdy kwoty są w walutach notowań."""
    value = request.session.get(CURRENCY_SESSION_KEY)
    return value if value in DISPLAY_CURRENCIES else None


def alerts(request) -> dict:
    """Zwraca liczbę wyzwolonych alertów do licznika w nawigacji."""
    return {"triggered_alerts": Alert.objects.filter(triggered_at__isnull=False).count()}


def currency(request) -> dict:
    """Zwraca wybraną walutę wyświetlania i dostępne waluty do przełącznika w nagłówku."""
    return {"display_currency": display_currency(request), "display_currencies": DISPLAY_CURRENCIES}
