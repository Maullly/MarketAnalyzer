"""Modele danych rynkowych: instrumenty, notowania dzienne i godzinowe (OHLCV) oraz historia pobrań."""

import datetime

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
    instrument_type = models.CharField("typ", max_length=10, choices=Type.choices)
    currency = models.CharField(
        "waluta notowań", max_length=10, help_text="Kod ISO 4217 (USD, PLN) albo stablecoina (USDT)."
    )
    exchange = models.CharField("giełda", max_length=50, blank=True)
    is_active = models.BooleanField("aktywny", default=True, help_text="Collector pobiera tylko aktywne instrumenty.")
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
