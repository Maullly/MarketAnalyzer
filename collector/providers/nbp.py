"""Dostawca kursów walut: średnie kursy z tabeli A API Narodowego Banku Polskiego (bez klucza)."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from .base import ProviderError, get_json

RATES_URL = "https://api.nbp.pl/api/exchangerates/rates/a/{code}/{start}/{end}/"
# API odrzuca zakresy dłuższe niż 93 dni, więc dłuższy okres pobieramy kawałkami.
MAX_RANGE_DAYS = 90
# Na brak tabeli w zakresie (weekend, święto) API odpowiada kodem 404 z tym tekstem.
NO_DATA = "Brak danych"


@dataclass(frozen=True)
class Rate:
    """Średni kurs waluty w złotych z dnia publikacji tabeli."""

    rate_date: date
    rate_pln: Decimal


class NbpProvider:
    """Średnie kursy walut w złotych; tabela A obejmuje m.in. USD, EUR, GBP i CHF, publikowana w dni robocze."""

    name = "nbp"

    def rates(self, code: str, start: date, end: date) -> list[Rate]:
        """Zwraca kursy waluty `code` z dni od `start` do `end` włącznie; nieznana waluta daje `ProviderError`."""
        result = []
        chunk_start = start
        while chunk_start <= end:
            chunk_end = min(chunk_start + timedelta(days=MAX_RANGE_DAYS - 1), end)
            result += self._range(code, chunk_start, chunk_end)
            chunk_start = chunk_end + timedelta(days=1)
        return result

    def _range(self, code: str, start: date, end: date) -> list[Rate]:
        url = RATES_URL.format(code=code.lower(), start=start.isoformat(), end=end.isoformat())
        try:
            data = get_json(url, {"format": "json"})
        except ProviderError as exc:
            if NO_DATA in str(exc):
                return []
            raise ProviderError(f"NBP nie podaje kursu {code}: {exc}") from exc
        return parse_rates(data)


def parse_rates(data: dict) -> list[Rate]:
    """Zamienia odpowiedź API NBP na kursy; rzuca `ProviderError` przy nieoczekiwanym formacie."""
    try:
        return [
            Rate(date.fromisoformat(row["effectiveDate"]), Decimal(str(row["mid"])))
            for row in data["rates"]
        ]
    except (KeyError, TypeError, ValueError) as exc:
        raise ProviderError(f"Nieoczekiwany format odpowiedzi NBP: {exc!r}") from exc
