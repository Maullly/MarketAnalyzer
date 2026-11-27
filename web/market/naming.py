"""Krótkie, czytelne nazwy instrumentów; moduł bez zależności od Django (używa go także collector)."""

import re

# Formy prawne na końcu nazw spółek, zbędne w krótkiej nazwie (S.A., Spółka Akcyjna, Inc., plc ...).
LEGAL_SUFFIX = re.compile(
    r"[\s,]+(S\.?\s?A\.?|Sp[oóÓ]+[lł]ka\s+Akcyjna|Inc\.?|Incorporated|Corporation|Corp\.?|plc|N\.?V\.?|AG|SE|"
    r"Ltd\.?|Limited|Co\.?)$",
    re.IGNORECASE,
)


def short_name(name: str) -> str:
    """Zwraca nazwę bez formy prawnej spółki na końcu, np. „Apple” z „Apple Inc.”."""
    name = name.strip()
    while (shorter := LEGAL_SUFFIX.sub("", name)) != name:
        name = shorter
    return name


# Dłuższa nazwa nie mieści się czytelnie na chipach i w legendzie wykresu.
MAX_DISPLAY_LENGTH = 20


# Yahoo podaje dla części walorów GPW zamiast nazwy kod notowania, np. „WIG20 D.WIND PLN” albo „PKN C.XWAR PLN”.
GPW_CODE_NAME = re.compile(r"\b[A-Z]\.[A-Z]+ PLN$")


def display_name_for(name: str, symbol: str, instrument_type: str) -> str:
    """Zwraca krótką nazwę: nazwę bez formy prawnej, a dla nazwy zbyt długiej albo będącej kodem GPW - ticker."""
    if instrument_type == "crypto":
        return name.split("/")[0]
    short = short_name(name)
    if len(short) > MAX_DISPLAY_LENGTH or GPW_CODE_NAME.search(short):
        # Ticker bez końcówki giełdy i znaku indeksu, np. PKO z PKO.WA, WIG20 z WIG20.WA.
        return symbol.split(".")[0].lstrip("^")
    return short
