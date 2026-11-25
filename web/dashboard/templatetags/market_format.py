from django import template
from django.utils.formats import number_format
from django.utils.html import format_html

register = template.Library()


@register.filter
def signed_pct(value, decimals: int = 2):
    """Zmiana procentowa ze znakiem i strzałką (kierunek czytelny także bez koloru); pusta wartość to kreska."""
    if value is None:
        return "–"
    if value > 0:
        css, arrow, sign = "up", "▲", "+"
    elif value < 0:
        css, arrow, sign = "down", "▼", "−"
    else:
        css, arrow, sign = "flat", "", ""
    return format_html(
        '<span class="delta {}">{} {}{}%</span>', css, arrow, sign, number_format(abs(value), decimals)
    )
