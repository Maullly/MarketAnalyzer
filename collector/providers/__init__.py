"""Dostawcy danych rynkowych; każdy typ instrumentu ma jednego dostawcę."""

from .base import Bar, InstrumentInfo, IntradayBar, Provider, ProviderError
from .binance import BinanceProvider
from .yahoo import YahooProvider

# Klucze to wartości typu instrumentu z modelu Instrument, zapisane wprost, żeby ten pakiet
# nie zależał od Django.
PROVIDERS: dict[str, Provider] = {
    "crypto": BinanceProvider(),
    "stock": YahooProvider(),
    "index": YahooProvider(),
}

__all__ = ["PROVIDERS", "Bar", "InstrumentInfo", "IntradayBar", "Provider", "ProviderError"]
