"""Wyszukiwanie instrumentów do dodania: akcje i indeksy z Yahoo, kryptowaluty jako pary Binance. Bez Django."""

import re
from dataclasses import asdict, dataclass

from market.naming import short_name

from .providers import PROVIDERS
from .providers.base import SearchHit

# Waluta notowania par Binance podpowiadanych dla kryptowalut znalezionych w Yahoo.
QUOTE_ASSET = "USDT"
MAX_RESULTS = 8
# Symbol pary Binance wpisany wprost, np. SOLUSDT albo ETHBTC.
PAIR_PATTERN = re.compile(r"^[A-Z0-9]{2,12}(USDT|USDC|FDUSD|BTC|ETH|BNB|EUR)$")


@dataclass(frozen=True)
class Suggestion:
    """Podpowiedź do formularza dodania instrumentu: symbol dostawcy, typ, nazwy i giełda."""

    symbol: str
    instrument_type: str
    name: str
    display_name: str
    exchange: str

    def as_dict(self) -> dict:
        return asdict(self)


def search(query: str) -> list[Suggestion]:
    """Zwraca podpowiedzi dla zapytania (nazwa albo symbol); rzuca `ProviderError`, gdy Yahoo nie odpowiada."""
    query = query.strip()
    if len(query) < 2:
        return []
    hits = PROVIDERS["stock"].search(query)
    suggestions = [_market_suggestion(hit) for hit in hits if hit.instrument_type != "crypto"]
    crypto = _crypto_suggestions(query, [hit for hit in hits if hit.instrument_type == "crypto"])
    # Kolejność jak w wynikach Yahoo: kryptowaluty na początku, gdy to one pasują najlepiej.
    ordered = crypto + suggestions if hits and hits[0].instrument_type == "crypto" else suggestions + crypto
    return ordered[:MAX_RESULTS]


def _market_suggestion(hit: SearchHit) -> Suggestion:
    return Suggestion(hit.symbol, hit.instrument_type, hit.name, short_name(hit.name), hit.exchange)


def _crypto_suggestions(query: str, hits: list[SearchHit]) -> list[Suggestion]:
    """Zamienia kryptowaluty z Yahoo (np. BTC-USD, „Bitcoin USD”) na istniejące pary Binance z USDT."""
    names = {}
    for hit in hits:
        base = hit.symbol.split("-")[0].upper()
        # Yahoo dopisuje walutę wyceny do nazwy kryptowaluty, np. „Bitcoin USD”.
        names.setdefault(f"{base}{QUOTE_ASSET}", re.sub(r"\s+[A-Z]{3}$", "", hit.name))
    typed = query.upper()
    if PAIR_PATTERN.match(typed):
        names.setdefault(typed, "")
    existing = PROVIDERS["crypto"].existing_pairs(list(names))
    return [
        Suggestion(pair, "crypto", name or pair, name or pair.removesuffix(QUOTE_ASSET), "Binance")
        for pair, name in names.items()
        if pair in existing
    ]
