"""Modele danych rynkowych: instrumenty, notowania (dzienne i godzinowe), historia pobrań, alerty, portfel i kursy walut."""

import datetime
from dataclasses import dataclass
from decimal import Decimal

from django.db import models
from django.db.models import F, Q
from django.utils import timezone



class Instrument(models.Model):
    """Instrument finansowy (akcja, kryptowaluta albo indeks), dla którego collector pobiera notowania."""

    class Type(models.TextChoices):
        STOCK = "stock", "akcja"
        CRYPTO = "crypto", "kryptowaluta"
        # Indeks albo fundusz ETF odwzorowujący indeks - punkt odniesienia w porównaniach.
        INDEX = "index", "indeks"

    # Symbol w zapisie dostawcy danych, np. AAPL, CDR.WA, BTC-USD.
    symbol = models.CharField("symbol", max_length=32)
    name = models.CharField("nazwa", max_length=200)
    display_name = models.CharField(
        "krótka nazwa", max_length=60, blank=True, help_text="Nazwa wyświetlana na wykresach i listach, np. Apple."
    )
    instrument_type = models.CharField("typ", max_length=10, choices=Type.choices)
    currency = models.CharField(
        "waluta notowań", max_length=10, help_text="Kod ISO 4217 (USD, PLN) albo stablecoina (USDT)."
    )
    exchange = models.CharField("giełda", max_length=50, blank=True)
    is_active = models.BooleanField("aktywny", default=True, help_text="Collector pobiera tylko aktywne instrumenty.")
    # Numer koloru w palecie wykresów zapamiętany przy instrumencie, żeby kolory pozostałych się nie zmieniały;
    # ukrycie albo usunięcie instrumentu zwalnia kolor dla kolejnego.
    color_slot = models.PositiveSmallIntegerField("kolor na wykresach", null=True, blank=True, editable=False)
    created_at = models.DateTimeField("utworzono", auto_now_add=True)

    class Meta:
        verbose_name = "instrument"
        verbose_name_plural = "instrumenty"
        ordering = ["symbol"]
        constraints = [
            models.UniqueConstraint(fields=["symbol", "instrument_type"], name="instrument_symbol_type_unique"),
        ]

    def __str__(self) -> str:
        return f"{self.symbol} ({self.name})"

    @property
    def label(self) -> str:
        """Czytelna nazwa do wyświetlania: krótka nazwa, a bez niej symbol."""
        return self.display_name or self.symbol

    @property
    def title(self) -> str:
        """Nazwa do komunikatów: krótka nazwa z symbolem, np. „Apple (AAPL)”, a bez krótkiej nazwy sam symbol."""
        return f"{self.label} ({self.symbol})" if self.label != self.symbol else self.symbol

    def latest_close(self) -> "LatestClose | None":
        """Zwraca najnowszą cenę zamknięcia ze świecy godzinowej albo dziennej; None, gdy brak notowań."""
        daily = self.quotes.order_by("-trade_date").values("trade_date", "close").first()
        hourly = self.intraday_quotes.order_by("-timestamp").values("timestamp", "close").first()
        # Świeca godzinowa z dnia ostatniego notowania dziennego jest od niego aktualniejsza (sesja w toku).
        if hourly and (not daily or timezone.localdate(hourly["timestamp"]) >= daily["trade_date"]):
            return LatestClose(hourly["close"], timezone.localtime(hourly["timestamp"]))
        return LatestClose(daily["close"], daily["trade_date"]) if daily else None

    def close_on(self, day: datetime.date) -> "LatestClose | None":
        """Zwraca cenę zamknięcia z dnia `day` albo z ostatniego wcześniejszego notowania; None, gdy go brak.

        Dla dnia trwającej sesji jest to najnowsza świeca godzinowa, jak w `latest_close`.
        """
        latest = self.latest_close()
        if latest and _local_day(latest.at) <= day:
            return latest
        daily = self.quotes.filter(trade_date__lte=day).order_by("-trade_date").values("trade_date", "close").first()
        return LatestClose(daily["close"], daily["trade_date"]) if daily else None

    def daily_change_pct(self) -> "Decimal | None":
        """Zwraca zmianę ostatniego zamknięcia dziennego względem poprzedniego w procentach albo None."""
        closes = list(self.quotes.order_by("-trade_date").values_list("close", flat=True)[:2])
        if len(closes) < 2 or not closes[1]:
            return None
        return (closes[0] / closes[1] - 1) * 100


@dataclass(frozen=True)
class LatestClose:
    """Ostatnia cena zamknięcia instrumentu i chwila notowania (dzień albo czas lokalny świecy godzinowej)."""

    value: Decimal
    at: datetime.date | datetime.datetime


def _local_day(moment: datetime.date | datetime.datetime) -> datetime.date:
    """Zwraca dzień notowania: datę notowania dziennego albo lokalną datę świecy godzinowej."""
    return moment.date() if isinstance(moment, datetime.datetime) else moment


def _ohlcv_constraints(prefix: str) -> list[models.CheckConstraint]:
    """Zwraca ograniczenia spójności notowania OHLCV z nazwami poprzedzonymi `prefix`."""
    return [
        models.CheckConstraint(condition=Q(low__gte=0), name=f"{prefix}_low_non_negative"),
        models.CheckConstraint(condition=Q(volume__gte=0), name=f"{prefix}_volume_non_negative"),
        models.CheckConstraint(
            condition=Q(low__lte=F("open"), open__lte=F("high")), name=f"{prefix}_open_within_range"
        ),
        models.CheckConstraint(
            condition=Q(low__lte=F("close"), close__lte=F("high")), name=f"{prefix}_close_within_range"
        ),
    ]


class OhlcvFields(models.Model):
    """Wspólne pola notowania: ceny otwarcia, maksimum, minimum, zamknięcia, wolumen i źródło danych."""

    # Osiem miejsc po przecinku, bo ceny części kryptowalut to ułamki centa.
    open = models.DecimalField("otwarcie", max_digits=20, decimal_places=8)
    high = models.DecimalField("maksimum", max_digits=20, decimal_places=8)
    low = models.DecimalField("minimum", max_digits=20, decimal_places=8)
    close = models.DecimalField("zamknięcie", max_digits=20, decimal_places=8)
    # Wolumen kryptowalut bywa ułamkowy, a akcji sięga miliardów sztuk.
    volume = models.DecimalField("wolumen", max_digits=28, decimal_places=8)
    source = models.CharField("źródło danych", max_length=50, help_text="Nazwa API, z którego pobrano notowanie.")
    fetched_at = models.DateTimeField("pobrano", auto_now=True)

    class Meta:
        abstract = True


class Quote(OhlcvFields):
    """Dzienne notowanie instrumentu: ceny otwarcia, maksimum, minimum, zamknięcia i wolumen."""

    instrument = models.ForeignKey(
        Instrument, on_delete=models.CASCADE, related_name="quotes", verbose_name="instrument"
    )
    trade_date = models.DateField("data notowania")

    class Meta:
        verbose_name = "notowanie"
        verbose_name_plural = "notowania"
        ordering = ["instrument", "trade_date"]
        # Ograniczenia w bazie, a nie tylko w Pythonie, bo collector może kiedyś zapisywać z pominięciem ORM.
        constraints = [
            models.UniqueConstraint(fields=["instrument", "trade_date"], name="quote_instrument_date_unique"),
            *_ohlcv_constraints("quote"),
        ]

    def __str__(self) -> str:
        return f"{self.instrument.symbol} {self.trade_date:%Y-%m-%d}: {self.close}"


class IntradayQuote(OhlcvFields):
    """Notowanie godzinowe instrumentu (świeca 1h); czas to początek świecy zapisany w UTC."""

    instrument = models.ForeignKey(
        Instrument, on_delete=models.CASCADE, related_name="intraday_quotes", verbose_name="instrument"
    )
    timestamp = models.DateTimeField("początek świecy")

    class Meta:
        verbose_name = "notowanie godzinowe"
        verbose_name_plural = "notowania godzinowe"
        ordering = ["instrument", "timestamp"]
        constraints = [
            models.UniqueConstraint(fields=["instrument", "timestamp"], name="intraday_instrument_time_unique"),
            *_ohlcv_constraints("intraday"),
        ]

    def __str__(self) -> str:
        return f"{self.instrument.symbol} {self.timestamp:%Y-%m-%d %H:%M}: {self.close}"


class FetchRun(models.Model):
    """Jedno uruchomienie pobierania notowań: kto je wywołał, kiedy, z jakim wynikiem i jakimi błędami."""

    class Trigger(models.TextChoices):
        SCHEDULE = "schedule", "harmonogram"
        WEB = "web", "przycisk na stronie"
        CLI = "cli", "wiersz poleceń"

    class Status(models.TextChoices):
        RUNNING = "running", "w trakcie"
        OK = "ok", "sukces"
        PARTIAL = "partial", "częściowy"
        ERROR = "error", "błąd"

    # Przebieg dłuższy niż limit zadania w harmonogramie uznajemy za przerwany (np. zamknięty proces).
    STALE_AFTER = datetime.timedelta(minutes=30)

    trigger = models.CharField("źródło", max_length=10, choices=Trigger.choices, default=Trigger.CLI)
    status = models.CharField("wynik", max_length=10, choices=Status.choices, default=Status.RUNNING)
    started_at = models.DateTimeField("rozpoczęto", auto_now_add=True)
    finished_at = models.DateTimeField("zakończono", null=True, blank=True)
    instruments_ok = models.PositiveIntegerField("instrumenty pobrane", default=0)
    instruments_failed = models.PositiveIntegerField("instrumenty z błędem", default=0)
    quotes_saved = models.PositiveIntegerField("zapisane notowania", default=0)
    errors = models.TextField("błędy", blank=True)

    class Meta:
        verbose_name = "pobranie notowań"
        verbose_name_plural = "pobrania notowań"
        ordering = ["-started_at"]

    def __str__(self) -> str:
        return f"{self.started_at:%Y-%m-%d %H:%M} {self.get_trigger_display()}: {self.get_status_display()}"

    def finish(self, errors: list[str]) -> None:
        """Zapisuje koniec przebiegu; wynik wynika z liczby instrumentów pobranych i zakończonych błędem."""
        if not self.instruments_failed:
            self.status = self.Status.OK
        elif self.instruments_ok:
            self.status = self.Status.PARTIAL
        else:
            self.status = self.Status.ERROR
        self.errors = "\n".join(errors)
        self.finished_at = timezone.now()
        self.save()

    @property
    def duration_seconds(self) -> float | None:
        """Czas trwania zakończonego przebiegu w sekundach; dla przebiegu w toku None."""
        return (self.finished_at - self.started_at).total_seconds() if self.finished_at else None

    @property
    def is_interrupted(self) -> bool:
        """Czy przebieg nie został zakończony w rozsądnym czasie (proces przerwany przed zapisem wyniku)."""
        return self.status == self.Status.RUNNING and timezone.now() - self.started_at > self.STALE_AFTER


def format_number(value: Decimal) -> str:
    """Zwraca liczbę bez zbędnych zer na końcu i bez notacji wykładniczej, np. 250 albo 0.00001234."""
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def format_pl(value: Decimal) -> str:
    """Zwraca liczbę jak `format_number`, ale z przecinkiem dziesiętnym - do komunikatów dla użytkownika."""
    return format_number(value).replace(".", ",")


class Alert(models.Model):
    """Alert cenowy instrumentu: warunek sprawdzany po każdym pobraniu notowań, wyzwalany jednorazowo."""

    class Condition(models.TextChoices):
        PRICE_ABOVE = "price_above", "cena co najmniej"
        PRICE_BELOW = "price_below", "cena co najwyżej"
        RISE = "rise", "wzrost dzienny o co najmniej (%)"
        FALL = "fall", "spadek dzienny o co najmniej (%)"

    instrument = models.ForeignKey(
        Instrument, on_delete=models.CASCADE, related_name="alerts", verbose_name="instrument"
    )
    condition = models.CharField("warunek", max_length=20, choices=Condition.choices)
    threshold = models.DecimalField(
        "próg", max_digits=20, decimal_places=8, help_text="Cena w walucie notowań albo zmiana w procentach."
    )
    created_at = models.DateTimeField("utworzono", auto_now_add=True)
    triggered_at = models.DateTimeField("wyzwolono", null=True, blank=True)
    triggered_value = models.DecimalField(
        "wartość przy wyzwoleniu", max_digits=20, decimal_places=8, null=True, blank=True
    )

    class Meta:
        verbose_name = "alert"
        verbose_name_plural = "alerty"
        ordering = ["instrument__symbol", "created_at"]
        constraints = [models.CheckConstraint(condition=Q(threshold__gt=0), name="alert_threshold_positive")]

    def __str__(self) -> str:
        return f"{self.instrument.title}: {self.describe()}"

    @property
    def is_triggered(self) -> bool:
        return self.triggered_at is not None

    @property
    def is_price(self) -> bool:
        """Czy warunek dotyczy ceny (a nie zmiany dziennej w procentach)."""
        return self.condition in (self.Condition.PRICE_ABOVE, self.Condition.PRICE_BELOW)

    def describe(self) -> str:
        """Zwraca opis warunku, np. „cena co najmniej 250 USD” albo „spadek dzienny o co najmniej 5%”."""
        if self.is_price:
            return f"{self.get_condition_display()} {format_pl(self.threshold)} {self.instrument.currency}"
        return f"{self.get_condition_display().removesuffix(' (%)')} {format_pl(self.threshold)}%"

    def current_value(self) -> Decimal | None:
        """Zwraca wartość sprawdzaną przez warunek (ostatnia cena albo zmiana dzienna); None bez notowań."""
        if self.is_price:
            latest = self.instrument.latest_close()
            return latest.value if latest else None
        return self.instrument.daily_change_pct()

    def is_met(self, value: Decimal | None) -> bool:
        """Czy wartość spełnia warunek alertu; brak wartości nigdy go nie spełnia."""
        if value is None:
            return False
        return {
            self.Condition.PRICE_ABOVE: value >= self.threshold,
            self.Condition.PRICE_BELOW: value <= self.threshold,
            self.Condition.RISE: value >= self.threshold,
            self.Condition.FALL: value <= -self.threshold,
        }[self.condition]

    def trigger(self, value: Decimal) -> None:
        """Oznacza alert jako wyzwolony przy podanej wartości; kolejne sprawdzenia go pomijają."""
        self.triggered_at = timezone.now()
        self.triggered_value = value
        self.save(update_fields=["triggered_at", "triggered_value"])

    def rearm(self) -> None:
        """Przywraca alert do oczekiwania, żeby mógł zostać wyzwolony ponownie."""
        self.triggered_at = None
        self.triggered_value = None
        self.save(update_fields=["triggered_at", "triggered_value"])


class Position(models.Model):
    """Pozycja w portfelu: zakup instrumentu w danej ilości, po cenie w walucie notowań, w danym dniu."""

    instrument = models.ForeignKey(
        Instrument, on_delete=models.CASCADE, related_name="positions", verbose_name="instrument"
    )
    quantity = models.DecimalField("ilość", max_digits=28, decimal_places=8)
    price = models.DecimalField(
        "cena zakupu", max_digits=20, decimal_places=8, help_text="Za sztukę, w walucie notowań."
    )
    bought_on = models.DateField("data zakupu")
    created_at = models.DateTimeField("utworzono", auto_now_add=True)

    class Meta:
        verbose_name = "pozycja"
        verbose_name_plural = "portfel"
        ordering = ["bought_on", "pk"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="position_quantity_positive"),
            models.CheckConstraint(condition=Q(price__gt=0), name="position_price_positive"),
        ]

    def __str__(self) -> str:
        price = f"{format_pl(self.price)} {self.instrument.currency}"
        return f"{format_pl(self.quantity)} × {self.instrument.title} po {price}"

    @property
    def cost(self) -> Decimal:
        """Koszt zakupu pozycji w walucie notowań."""
        return self.quantity * self.price


# Waluty dostępne w przełączniku wyświetlania; PLN jest walutą bazową kursów NBP.
DISPLAY_CURRENCIES = ["PLN", "USD", "EUR"]
BASE_CURRENCY = "PLN"
# Stablecoiny powiązane 1:1 z walutą, której kurs publikuje NBP (NBP nie notuje stablecoinów).
PEGGED_CURRENCIES = {"USDT": "USD", "USDC": "USD", "FDUSD": "USD"}


def rate_currency(currency: str) -> str:
    """Zwraca kod waluty, której kurs NBP przelicza `currency` (dla stablecoina waluta powiązania)."""
    return PEGGED_CURRENCIES.get(currency, currency)


class ExchangeRate(models.Model):
    """Średni kurs waluty w złotych z tabeli A NBP z dnia jego publikacji."""

    currency = models.CharField("waluta", max_length=3, help_text="Kod ISO 4217, np. USD.")
    rate_date = models.DateField("data kursu")
    rate_pln = models.DecimalField("kurs w PLN", max_digits=18, decimal_places=8)
    fetched_at = models.DateTimeField("pobrano", auto_now=True)

    class Meta:
        verbose_name = "kurs waluty"
        verbose_name_plural = "kursy walut"
        ordering = ["currency", "rate_date"]
        constraints = [
            models.UniqueConstraint(fields=["currency", "rate_date"], name="exchange_rate_currency_date_unique"),
            models.CheckConstraint(condition=Q(rate_pln__gt=0), name="exchange_rate_positive"),
        ]

    def __str__(self) -> str:
        return f"{self.currency} {self.rate_date:%Y-%m-%d}: {format_pl(self.rate_pln)} PLN"
