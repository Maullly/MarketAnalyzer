"""Wyszukiwanie instrumentów do dodania: akcje i indeksy z Yahoo, kryptowaluty jako pary Binance. Bez Django."""

import re
from dataclasses import asdict, dataclass

from market.naming import display_name_for

from .providers import PROVIDERS
from .providers.base import SearchHit

INSTRUMENT_TYPES = ("stock", "index", "crypto")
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


def search(query: str, instrument_type: str) -> list[Suggestion]:
    """Zwraca podpowiedzi danego typu dla zapytania; rzuca `ProviderError`, gdy Yahoo nie odpowiada."""
    if instrument_type not in INSTRUMENT_TYPES:
        raise ValueError(f"Nieznany typ instrumentu {instrument_type!r}")
    query = query.strip()
    if len(query) < 2:
        return []
    hits = [hit for hit in PROVIDERS["stock"].search(query) if instrument_type in hit.instrument_types]
    if instrument_type == "crypto":
        return _crypto_suggestions(query, hits)[:MAX_RESULTS]
    return _first_listings([_market_suggestion(hit, instrument_type) for hit in hits])[:MAX_RESULTS]


def _market_suggestion(hit: SearchHit, instrument_type: str) -> Suggestion:
    display = display_name_for(hit.name, hit.symbol, instrument_type)
    return Suggestion(hit.symbol, instrument_type, hit.name, display, hit.exchange)


def _first_listings(suggestions: list[Suggestion]) -> list[Suggestion]:
    """Zostawia jedno notowanie każdej spółki - pierwsze, czyli główne według Yahoo (np. XTB.WA, a nie 9PR.DU)."""
    seen, result = set(), []
    for suggestion in suggestions:
        key = suggestion.display_name.casefold()
        if key not in seen:
            seen.add(key)
            result.append(suggestion)
    return result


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
