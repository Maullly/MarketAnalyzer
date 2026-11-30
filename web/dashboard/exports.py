"""Eksport notowań i statystyk do plików CSV w dwóch wariantach: dla polskiego Excela i standardowym."""

import re
from dataclasses import dataclass
from datetime import date

import pandas as pd
from django.http import HttpResponse


@dataclass(frozen=True)
class CsvFormat:
    """Parametry pliku CSV: separator pól, znak dziesiętny i znacznik BOM na początku pliku."""

    sep: str
    decimal: str
    bom: bool


# Polski Excel oczekuje średnika i przecinka dziesiętnego, a bez znacznika BOM psuje polskie znaki.
FORMATS = {
    "excel": CsvFormat(sep=";", decimal=",", bom=True),
    "standard": CsvFormat(sep=",", decimal=".", bom=False),
}
DEFAULT_FORMAT = "excel"

QUOTE_COLUMNS = {
    "open": "otwarcie",
    "high": "maksimum",
    "low": "minimum",
    "close": "zamkniecie",
    "volume": "wolumen",
    "return_pct": "stopa_zwrotu_proc",
    "sma_20": "sma_20",
    "sma_50": "sma_50",
    "bb_upper": "bollinger_gorna",
    "bb_lower": "bollinger_dolna",
    "rsi_14": "rsi_14",
    "macd": "macd",
    "macd_signal": "macd_sygnal",
    "macd_hist": "macd_histogram",
}


def csv_format(name: str | None) -> CsvFormat:
    """Zwraca wariant CSV po nazwie; nieznana albo pusta nazwa daje wariant dla Excela."""
    return FORMATS.get(name or DEFAULT_FORMAT, FORMATS[DEFAULT_FORMAT])


def quotes_table(df: pd.DataFrame, hourly: bool = False) -> pd.DataFrame:
    """Zwraca tabelę notowań do eksportu: data (dla świec 1h z godziną), OHLCV, stopa zwrotu i wskaźniki."""
    table = df.assign(return_pct=df["return"] * 100)[list(QUOTE_COLUMNS)]
    table = table.round({"return_pct": 4, "sma_20": 8, "sma_50": 8, "bb_upper": 8, "bb_lower": 8, "rsi_14": 2,
                         "macd": 8, "macd_signal": 8, "macd_hist": 8})
    table = table.rename(columns=QUOTE_COLUMNS)
    if hourly:
        # Przy zmianie czasu na zimowy godzina lokalna powtarza się, a czas UTC jednoznacznie odróżnia świece.
        table.insert(0, "czas_utc", table.index.tz_convert("UTC").strftime("%Y-%m-%d %H:%M"))
    table.index = table.index.strftime("%Y-%m-%d %H:%M" if hourly else "%Y-%m-%d")
    table.index.name = "czas" if hourly else "data"
    return table


def summary_table(rows: list[dict]) -> pd.DataFrame:
    """Zwraca tabelę statystyk instrumentów z przeglądu (jeden wiersz na instrument)."""
    records = []
    for row in rows:
        instrument, summary = row["instrument"], row["summary"]
        records.append({
            "symbol": instrument.symbol,
            "nazwa": instrument.name,
            "typ": instrument.get_instrument_type_display(),
            "waluta": row.get("currency", instrument.currency),
            "pierwsze_notowanie": summary.first_date.isoformat(),
            "ostatnie_notowanie": summary.last_date.isoformat(),
            "ostatnie_zamkniecie": summary.last_close,
            "zmiana_1d_proc": summary.change_1d_pct,
            "zmiana_w_okresie_proc": summary.period_return_pct,
            "zmiennosc_roczna_proc": summary.volatility_pct,
            "maks_obsuniecie_proc": summary.max_drawdown_pct,
            "minimum": summary.low,
            "maksimum": summary.high,
            "sredni_wolumen": summary.avg_volume,
            "rsi_14": summary.rsi,
        })
    percent = [c for c in records[0] if c.endswith("_proc")] if records else []
    return pd.DataFrame.from_records(records).round({c: 4 for c in percent} | {"sredni_wolumen": 2, "rsi_14": 2})


def export_filename(*parts: str | date) -> str:
    """Zwraca bezpieczną nazwę pliku CSV złożoną z części rozdzielonych podkreśleniem."""
    name = "_".join(str(part) for part in parts)
    return re.sub(r"[^A-Za-z0-9._-]", "-", name) + ".csv"


def csv_response(table: pd.DataFrame, filename: str, fmt: CsvFormat, index: bool) -> HttpResponse:
    """Zwraca odpowiedź HTTP z tabelą jako plikiem CSV do pobrania."""
    text = table.to_csv(sep=fmt.sep, decimal=fmt.decimal, index=index, lineterminator="\r\n")
    response = HttpResponse(("﻿" if fmt.bom else "") + text, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def portfolio_table(history: pd.DataFrame) -> pd.DataFrame:
    """Zwraca dzienną historię części portfela do eksportu: data, wartość, koszt zakupu i wynik."""
    table = history.assign(wynik=history["value"] - history["cost"]).round(2)
    table = table.rename(columns={"value": "wartosc", "cost": "koszt_zakupu"})
    table.index = table.index.strftime("%Y-%m-%d")
    table.index.name = "data"
    return table
