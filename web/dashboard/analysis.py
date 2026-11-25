"""Analiza notowań w Pandas: wskaźniki techniczne, statystyki okresu, porównanie i korelacja instrumentów."""

import math
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd
from market.models import Instrument, Quote

SMA_WINDOWS = (20, 50)
RSI_PERIOD = 14
BOLLINGER_WINDOW = 20
BOLLINGER_WIDTH = 2
RSI_OVERBOUGHT = 70
RSI_OVERSOLD = 30
# Akcje notowane są w dni sesyjne, kryptowaluty codziennie - od tego zależy roczne skalowanie zmienności.
PERIODS_PER_YEAR = {Instrument.Type.STOCK: 252, Instrument.Type.CRYPTO: 365}
# Zapas kalendarzowy na rozbieg wskaźników: SMA 50 potrzebuje 50 sesji, a wygładzanie Wildera w RSI
# zbiega do wartości liczonej na pełnej historii dopiero po ok. 100 sesjach.
WARMUP_DAYS = 150


@dataclass(frozen=True)
class Summary:
    """Statystyki instrumentu w wybranym okresie; zmiany i zmienność w procentach."""

    first_date: date
    last_date: date
    last_close: float
    change_1d_pct: float | None
    period_return_pct: float
    volatility_pct: float | None
    max_drawdown_pct: float
    high: float
    low: float
    avg_volume: float
    rsi: float | None = None

    @property
    def rsi_zone(self) -> str | None:
        """Strefa RSI: wykupienie (od 70), wyprzedanie (do 30), neutralna albo None, gdy brak wartości."""
        if self.rsi is None:
            return None
        if self.rsi >= RSI_OVERBOUGHT:
            return "wykupienie"
        if self.rsi <= RSI_OVERSOLD:
            return "wyprzedanie"
        return "neutralna"


def quotes_frame(instrument: Instrument, start: date) -> pd.DataFrame:
    """Zwraca notowania od `start` z OHLCV, stopą zwrotu, SMA, RSI i wstęgami Bollingera; indeks to data."""
    rows = (
        Quote.objects.filter(instrument=instrument, trade_date__gte=start - timedelta(days=WARMUP_DAYS))
        .order_by("trade_date")
        .values("trade_date", "open", "high", "low", "close", "volume")
    )
    df = pd.DataFrame.from_records(rows, columns=["trade_date", "open", "high", "low", "close", "volume"])
    if df.empty:
        return df
    df = df.set_index(pd.to_datetime(df.pop("trade_date"))).astype(float)
    df["return"] = df["close"].pct_change()
    for window in SMA_WINDOWS:
        df[f"sma_{window}"] = df["close"].rolling(window, min_periods=window).mean()
    df["rsi_14"] = rsi(df["close"], RSI_PERIOD)
    df["bb_upper"], df["bb_lower"] = bollinger_bands(df["close"], BOLLINGER_WINDOW, BOLLINGER_WIDTH)
    return df[df.index >= pd.Timestamp(start)]


def rsi(close: pd.Series, period: int = RSI_PERIOD) -> pd.Series:
    """Zwraca wskaźnik RSI (0-100) metodą Wildera; pierwsze `period` notowań nie ma wartości."""
    delta = close.diff()
    # Wygładzanie Wildera to średnia wykładnicza z wagą 1/okres.
    smoothing = {"alpha": 1 / period, "adjust": False, "min_periods": period}
    avg_gain = delta.clip(lower=0).ewm(**smoothing).mean()
    avg_loss = (-delta.clip(upper=0)).ewm(**smoothing).mean()
    result = 100 - 100 / (1 + avg_gain / avg_loss)
    # Same wzrosty dają dzielenie przez zero strat - RSI wynosi wtedy z definicji 100.
    return result.where(avg_loss != 0, 100.0).where(avg_gain.notna())


def bollinger_bands(close: pd.Series, window: int = BOLLINGER_WINDOW, width: float = BOLLINGER_WIDTH):
    """Zwraca górną i dolną wstęgę Bollingera: SMA z okna plus/minus `width` odchyleń standardowych populacji."""
    middle = close.rolling(window, min_periods=window).mean()
    spread = close.rolling(window, min_periods=window).std(ddof=0) * width
    return middle + spread, middle - spread


def max_drawdown(close: pd.Series) -> float:
    """Zwraca największy spadek od szczytu w okresie jako ułamek (wartość ujemna albo 0)."""
    return float((close / close.cummax() - 1).min())


def _last_value(df: pd.DataFrame, column: str) -> float | None:
    if column not in df or pd.isna(df[column].iloc[-1]):
        return None
    return float(df[column].iloc[-1])


def summarize(df: pd.DataFrame, periods_per_year: int) -> Summary:
    """Zwraca statystyki okresu dla ramki z `quotes_frame`; ramka musi mieć co najmniej jedno notowanie."""
    close = df["close"]
    returns = df["return"].iloc[1:]
    volatility = returns.std() * math.sqrt(periods_per_year) if len(returns) > 1 else None
    change_1d = close.iloc[-1] / close.iloc[-2] - 1 if len(close) > 1 else None
    return Summary(
        first_date=df.index[0].date(),
        last_date=df.index[-1].date(),
        last_close=float(close.iloc[-1]),
        change_1d_pct=None if change_1d is None else change_1d * 100,
        period_return_pct=(close.iloc[-1] / close.iloc[0] - 1) * 100,
        volatility_pct=None if volatility is None else volatility * 100,
        max_drawdown_pct=max_drawdown(close) * 100,
        high=float(df["high"].max()),
        low=float(df["low"].min()),
        avg_volume=float(df["volume"].mean()),
        rsi=_last_value(df, "rsi_14"),
    )


def normalized(closes: dict[str, pd.Series]) -> pd.DataFrame:
    """Zwraca ceny zamknięcia przeskalowane tak, że pierwsze notowanie każdego instrumentu to 100."""
    return pd.DataFrame({symbol: close / close.iloc[0] * 100 for symbol, close in closes.items() if not close.empty})


def returns_correlation(closes: dict[str, pd.Series]) -> pd.DataFrame:
    """Zwraca macierz korelacji dziennych stóp zwrotu liczonych na wspólnych dniach notowań."""
    # Tylko dni, w których notowane są wszystkie instrumenty: kryptowaluty mają też weekendy, a stopa
    # zwrotu akcji z poniedziałku obejmuje cały weekend, więc obie muszą liczyć ten sam odcinek czasu.
    common = pd.DataFrame(closes).dropna(how="any")
    return common.pct_change().iloc[1:].corr()
