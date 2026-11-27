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
