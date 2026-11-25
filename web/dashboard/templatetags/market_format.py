from django import template
from django.utils.formats import number_format
from django.utils.html import format_html

register = template.Library()


@register.filter
def price(value):
    """Cena z separatorem tysięcy i liczbą miejsc po przecinku dobraną do jej poziomu (2, 4 albo 8)."""
    if value is None:
        return "–"
    decimals = 2 if abs(value) >= 10 else 4 if abs(value) >= 0.1 else 8
    return number_format(value, decimals, force_grouping=True)


def _signed(value, decimals: int, unit: str):
    if value is None:
        return "–"
    if value > 0:
        css, arrow, sign = "up", "▲", "+"
    elif value < 0:
        css, arrow, sign = "down", "▼", "−"
    else:
        css, arrow, sign = "flat", "", ""
    return format_html(
        '<span class="delta {}">{} {}{}{}</span>', css, arrow, sign, number_format(abs(value), decimals), unit
    )


@register.filter
def signed_pct(value, decimals: int = 2):
    """Zmiana procentowa ze znakiem i strzałką (kierunek czytelny także bez koloru); pusta wartość to kreska."""
    return _signed(value, decimals, "%")


@register.filter
def signed_pp(value, decimals: int = 2):
    """Różnica w punktach procentowych ze znakiem i strzałką; pusta wartość to kreska."""
    return _signed(value, decimals, " p.p.")
