"""Dane wspólne dla wszystkich stron dashboardu."""

from market.models import Alert


def alerts(request) -> dict:
    """Zwraca liczbę wyzwolonych alertów do licznika w nawigacji."""
    return {"triggered_alerts": Alert.objects.filter(triggered_at__isnull=False).count()}
