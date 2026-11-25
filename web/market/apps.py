from django.apps import AppConfig


class MarketConfig(AppConfig):
    """Wspólna warstwa danych: instrumenty i notowania zapisywane przez collector, czytane przez dashboard."""

    name = "market"
    verbose_name = "Dane rynkowe"
