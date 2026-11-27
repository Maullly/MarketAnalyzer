"""Analiza notowań w Pandas: wskaźniki, statystyki okresu, porównanie i korelacja instrumentów oraz portfel."""

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import pandas as pd
from django.utils import timezone
from market.models import Instrument, IntradayQuote, Position, Quote

SMA_WINDOWS = (20, 50)
RSI_PERIOD = 14
BOLLINGER_WINDOW = 20
BOLLINGER_WIDTH = 2
RSI_OVERBOUGHT = 70
RSI_OVERSOLD = 30
MACD_FAST, MACD_SLOW, MACD_SIGNAL = 12, 26, 9
# Akcje notowane są w dni sesyjne, kryptowaluty codziennie - od tego zależy roczne skalowanie zmienności.
PERIODS_PER_YEAR = {Instrument.Type.STOCK: 252, Instrument.Type.INDEX: 252, Instrument.Type.CRYPTO: 365}
# Zapas kalendarzowy na rozbieg wskaźników: SMA 50 potrzebuje 50 sesji, a wygładzanie Wildera w RSI
# zbiega do wartości liczonej na pełnej historii dopiero po ok. 100 sesjach.
WARMUP_DAYS = 150
# Ten sam rozbieg dla świec godzinowych liczony w świecach, bo ich liczba na dzień zależy od rynku.
WARMUP_BARS = 150
OHLCV = ["open", "high", "low", "close", "volume"]


@dataclass(frozen=True)
class Summary:
    """Statystyki instrumentu w wybranym okresie; zmiany i zmienność w procentach."""

    first_date: date
    last_date: date
    # Czas ostatniego notowania; dla świec godzinowych także z godziną.
    last_at: datetime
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
    """Zwraca notowania od `start` z OHLCV, stopą zwrotu, SMA, RSI, wstęgami Bollingera i MACD; indeks to data."""
    rows = (
        Quote.objects.filter(instrument=instrument, trade_date__gte=start - timedelta(days=WARMUP_DAYS))
        .order_by("trade_date")
        .values("trade_date", *OHLCV)
    )
    df = pd.DataFrame.from_records(rows, columns=["trade_date", *OHLCV])
    if df.empty:
        return df
    df = df.set_index(pd.to_datetime(df.pop("trade_date"))).astype(float)
    return with_indicators(df)[lambda d: d.index >= pd.Timestamp(start)]


def intraday_frame(instrument: Instrument, start: datetime) -> pd.DataFrame:
    """Zwraca świece godzinowe od `start` z kolumnami jak w `quotes_frame`; indeks to czas lokalny ze strefą."""
    quotes = IntradayQuote.objects.filter(instrument=instrument)
    warmup = quotes.filter(timestamp__lt=start).order_by("-timestamp").values_list("timestamp", flat=True)
    first = next(iter(warmup[WARMUP_BARS - 1:WARMUP_BARS]), None) or warmup.last() or start
    rows = quotes.filter(timestamp__gte=first).order_by("timestamp").values("timestamp", *OHLCV)
    df = pd.DataFrame.from_records(rows, columns=["timestamp", *OHLCV])
    if df.empty:
        return df
    # Indeks ze strefą, a nie sam czas lokalny, żeby godzina powtórzona przy zmianie czasu nie dała duplikatów.
    index = pd.to_datetime(df.pop("timestamp"), utc=True).dt.tz_convert(timezone.get_current_timezone_name())
    df = df.set_index(pd.DatetimeIndex(index)).astype(float)
    return with_indicators(df)[lambda d: d.index >= pd.Timestamp(start)]


def with_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Dopisuje do notowań OHLCV stopę zwrotu, SMA 20/50, RSI 14, wstęgi Bollingera i MACD liczone na świecach."""
    df["return"] = df["close"].pct_change()
    for window in SMA_WINDOWS:
        df[f"sma_{window}"] = df["close"].rolling(window, min_periods=window).mean()
    df["rsi_14"] = rsi(df["close"], RSI_PERIOD)
    df["bb_upper"], df["bb_lower"] = bollinger_bands(df["close"], BOLLINGER_WINDOW, BOLLINGER_WIDTH)
    df["macd"], df["macd_signal"], df["macd_hist"] = macd(df["close"])
    return df


def macd(close: pd.Series, fast: int = MACD_FAST, slow: int = MACD_SLOW, signal: int = MACD_SIGNAL):
    """Zwraca linię MACD (EMA szybka minus wolna), linię sygnału (EMA z MACD) i histogram (różnica obu)."""
    def ema(series: pd.Series, span: int) -> pd.Series:
        return series.ewm(span=span, adjust=False, min_periods=span).mean()

    line = ema(close, fast) - ema(close, slow)
    signal_line = ema(line.dropna(), signal).reindex(close.index)
    return line, signal_line, line - signal_line


def rsi(close: pd.Series, period: int = RSI_PERIOD) -> pd.Series:
    """Zwraca wskaźnik RSI (0-100) metodą Wildera; pierwsze `period` notowań nie ma wartości."""
    delta = close.diff()
    # Wygładzanie Wildera to średnia wykładnicza z wagą 1/okres.
    smoothing = {"alpha": 1 / period, "adjust": False, "min_periods": period}
    avg_gain = delta.clip(lower=0).ewm(**smoothing).mean()
    avg_loss = (-delta.clip(upper=0)).ewm(**smoothing).mean()
    result = 100 - 100 / (1 + avg_gain / avg_loss)
    # Same wzrosty dają dzielenie przez zero strat - RSI wynosi wtedy z definicji 100, a brak jakichkolwiek
    # zmian ceny to stan neutralny (50), a nie wykupienie.
    result = result.where(avg_loss != 0, 100.0).where((avg_gain != 0) | (avg_loss != 0), 50.0)
    return result.where(avg_gain.notna())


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


def bars_per_year(df: pd.DataFrame, instrument_type: str) -> float:
    """Zwraca liczbę świec w roku do skalowania zmienności: mediana świec na dzień razy liczba dni notowań."""
    per_day = df.groupby(df.index.date).size().median()
    return float(per_day * PERIODS_PER_YEAR[instrument_type])


def summarize(df: pd.DataFrame, periods_per_year: float) -> Summary:
    """Zwraca statystyki okresu dla ramki z `quotes_frame`; ramka musi mieć co najmniej jedno notowanie."""
    close = df["close"]
    returns = df["return"].iloc[1:]
    volatility = returns.std() * math.sqrt(periods_per_year) if len(returns) > 1 else None
    change_1d = close.iloc[-1] / close.iloc[-2] - 1 if len(close) > 1 else None
    return Summary(
        first_date=df.index[0].date(),
        last_date=df.index[-1].date(),
        last_at=df.index[-1].to_pydatetime(),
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


@dataclass(frozen=True)
class BenchmarkComparison:
    """Porównanie instrumentu z punktem odniesienia na wspólnych dniach notowań; zwroty w procentach."""

    normalized: pd.DataFrame
    first_date: date
    last_date: date
    days: int
    return_pct: float
    benchmark_return_pct: float
    beta: float | None
    correlation: float | None

    @property
    def excess_pct(self) -> float:
        """Różnica zwrotów instrumentu i punktu odniesienia w punktach procentowych."""
        return self.return_pct - self.benchmark_return_pct


def compare_with_benchmark(close: pd.Series, benchmark_close: pd.Series) -> BenchmarkComparison | None:
    """Porównuje ceny zamknięcia z punktem odniesienia; None, gdy wspólnych notowań jest mniej niż dwa."""
    # Tylko wspólne dni, żeby oba zwroty obejmowały ten sam odcinek czasu (np. akcja i kryptowaluta).
    common = pd.DataFrame({"instrument": close, "benchmark": benchmark_close}).dropna()
    if len(common) < 2:
        return None
    returns = common.pct_change().iloc[1:]
    variance = returns["benchmark"].var()
    enough = len(returns) > 2 and variance > 0
    return BenchmarkComparison(
        normalized=common / common.iloc[0] * 100,
        first_date=common.index[0].date(),
        last_date=common.index[-1].date(),
        days=len(common),
        return_pct=(common["instrument"].iloc[-1] / common["instrument"].iloc[0] - 1) * 100,
        benchmark_return_pct=(common["benchmark"].iloc[-1] / common["benchmark"].iloc[0] - 1) * 100,
        beta=float(returns["instrument"].cov(returns["benchmark"]) / variance) if enough else None,
        correlation=float(returns["instrument"].corr(returns["benchmark"])) if enough else None,
    )


def default_benchmark(instrument: Instrument, candidates: list[Instrument]) -> Instrument | None:
    """Wybiera domyślny punkt odniesienia: dla kryptowaluty BTC, dla akcji indeks w tej samej walucie."""
    others = [c for c in candidates if c.pk != instrument.pk]
    if instrument.instrument_type == Instrument.Type.CRYPTO:
        return next((c for c in others if c.symbol.startswith("BTC") and c.instrument_type == Instrument.Type.CRYPTO), None)
    if instrument.instrument_type == Instrument.Type.STOCK:
        return next(
            (c for c in others if c.instrument_type == Instrument.Type.INDEX and c.currency == instrument.currency), None
        )
    return None


@dataclass(frozen=True)
class Holding:
    """Pozycje jednego instrumentu zsumowane: ilość, koszt zakupu i ostatnia cena; kwoty w walucie notowań."""

    instrument: Instrument
    quantity: float
    cost: float
    # Ostatnia cena zamknięcia i jej chwila; None, gdy instrument nie ma jeszcze notowań.
    price: float | None
    price_at: date | datetime | None

    @property
    def avg_price(self) -> float:
        return self.cost / self.quantity

    @property
    def value(self) -> float:
        """Bieżąca wartość; bez notowań wycena po koszcie zakupu."""
        return self.quantity * self.price if self.price is not None else self.cost

    @property
    def pnl(self) -> float:
        return self.value - self.cost

    @property
    def pnl_pct(self) -> float:
        return self.pnl / self.cost * 100


@dataclass(frozen=True)
class CurrencyPortfolio:
    """Część portfela w jednej walucie: zsumowane pozycje, koszt, wartość i dzienna historia wartości."""

    currency: str
    holdings: list[Holding]
    history: pd.DataFrame

    @property
    def cost(self) -> float:
        return sum(h.cost for h in self.holdings)

    @property
    def value(self) -> float:
        return sum(h.value for h in self.holdings)

    @property
    def pnl(self) -> float:
        return self.value - self.cost

    @property
    def pnl_pct(self) -> float:
        return self.pnl / self.cost * 100

    def share_pct(self, holding: Holding) -> float:
        """Udział pozycji w wartości tej części portfela w procentach."""
        return holding.value / self.value * 100 if self.value else 0.0


def portfolio(positions: list[Position]) -> list[CurrencyPortfolio]:
    """Grupuje pozycje według waluty notowań (bez przeliczania walut), waluty w kolejności alfabetycznej."""
    by_currency: dict[str, list[Position]] = {}
    for position in positions:
        by_currency.setdefault(position.instrument.currency, []).append(position)
    return [
        CurrencyPortfolio(currency, _holdings(group), portfolio_history(group))
        for currency, group in sorted(by_currency.items())
    ]


def _holdings(positions: list[Position]) -> list[Holding]:
    by_instrument: dict[int, list[Position]] = {}
    for position in positions:
        by_instrument.setdefault(position.instrument_id, []).append(position)
    result = []
    for group in by_instrument.values():
        instrument = group[0].instrument
        latest = instrument.latest_close()
        result.append(Holding(
            instrument=instrument,
            quantity=float(sum(p.quantity for p in group)),
            cost=float(sum(p.cost for p in group)),
            price=float(latest.value) if latest else None,
            price_at=latest.at if latest else None,
        ))
    return sorted(result, key=lambda h: -h.value)


def portfolio_history(positions: list[Position]) -> pd.DataFrame:
    """Zwraca dzienną wartość i koszt pozycji od pierwszego zakupu; indeks to dni notowań dowolnej z nich."""
    start = min(p.bought_on for p in positions)
    # Zapas przed pierwszym zakupem, żeby zakup w dzień bez sesji miał cenę z poprzedniego notowania.
    rows = Quote.objects.filter(
        instrument__in={p.instrument_id for p in positions}, trade_date__gte=start - timedelta(days=14)
    ).values_list("instrument_id", "trade_date", "close")
    quotes = pd.DataFrame.from_records(rows, columns=["instrument", "trade_date", "close"])
    closes = (
        quotes.assign(trade_date=pd.to_datetime(quotes["trade_date"]), close=quotes["close"].astype(float))
        .pivot(index="trade_date", columns="instrument", values="close")
        if not quotes.empty else pd.DataFrame()
    )
    days = closes.index.union(pd.to_datetime([p.bought_on for p in positions])).sort_values()
    closes = closes.reindex(days).ffill()
    days = days[days >= pd.Timestamp(start)]

    value = pd.Series(0.0, index=days)
    cost = pd.Series(0.0, index=days)
    for p in positions:
        held = days >= pd.Timestamp(p.bought_on)
        price = closes.get(p.instrument_id, pd.Series(float("nan"), index=days)).reindex(days)
        # Przed pierwszym notowaniem instrumentu pozycja wyceniana jest po cenie zakupu.
        price = price.fillna(float(p.price))
        value += (price * float(p.quantity)).where(held, 0.0)
        cost += pd.Series(float(p.cost), index=days).where(held, 0.0)
    return pd.DataFrame({"value": value, "cost": cost})
