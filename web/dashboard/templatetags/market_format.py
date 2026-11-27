import datetime
from decimal import Decimal

from django import template
from django.utils.formats import number_format
from django.utils.html import format_html
from market.models import format_number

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
        '<span class="delta {}">{} {}{}{}</span>', css, arrow, sign, number_format(abs(value), decimals, force_grouping=True), unit
    )


@register.filter
def signed_pct(value, decimals: int = 2):
    """Zmiana procentowa ze znakiem i strzałką (kierunek czytelny także bez koloru); pusta wartość to kreska."""
    return _signed(value, decimals, "%")


@register.filter
def signed_pp(value, decimals: int = 2):
    """Różnica w punktach procentowych ze znakiem i strzałką; pusta wartość to kreska."""
    return _signed(value, decimals, " p.p.")


@register.filter
def signed_amount(value, currency: str = ""):
    """Kwota ze znakiem, strzałką i walutą (np. ▲ +125,40 USD), dwa miejsca po przecinku; pusta wartość to kreska."""
    return _signed(value, 2, f" {currency}" if currency else "")


@register.filter
def amount(value):
    """Kwota z separatorem tysięcy i dwoma miejscami po przecinku."""
    return "–" if value is None else number_format(value, 2, force_grouping=True)


@register.filter
def quantity(value):
    """Ilość z separatorem tysięcy i tylko potrzebnymi miejscami po przecinku (np. 10 albo 0,05)."""
    text = format_number(Decimal(str(value)))
    decimals = len(text.partition(".")[2])
    return number_format(Decimal(text), decimals, force_grouping=True)


@register.filter
def quote_time(value):
    """Chwila notowania: dla świecy godzinowej data z godziną, dla notowania dziennego sama data."""
    if isinstance(value, datetime.datetime):
        return f"{value:%Y-%m-%d %H:%M}"
    return f"{value:%Y-%m-%d}"
