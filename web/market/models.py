"""Modele danych rynkowych: instrumenty finansowe i ich dzienne notowania (OHLCV)."""

from django.db import models
from django.db.models import F, Q


class Instrument(models.Model):
    """Instrument finansowy (akcja lub kryptowaluta), dla którego collector pobiera notowania."""

    class Type(models.TextChoices):
        STOCK = "stock", "akcja"
        CRYPTO = "crypto", "kryptowaluta"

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


class Quote(models.Model):
    """Dzienne notowanie instrumentu: ceny otwarcia, maksimum, minimum, zamknięcia i wolumen."""

    instrument = models.ForeignKey(
        Instrument, on_delete=models.CASCADE, related_name="quotes", verbose_name="instrument"
    )
    trade_date = models.DateField("data notowania")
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
        verbose_name = "notowanie"
        verbose_name_plural = "notowania"
        ordering = ["instrument", "trade_date"]
        # Ograniczenia w bazie, a nie tylko w Pythonie, bo collector może kiedyś zapisywać z pominięciem ORM.
        constraints = [
            models.UniqueConstraint(fields=["instrument", "trade_date"], name="quote_instrument_date_unique"),
            models.CheckConstraint(condition=Q(low__gte=0), name="quote_low_non_negative"),
            models.CheckConstraint(condition=Q(volume__gte=0), name="quote_volume_non_negative"),
            models.CheckConstraint(
                condition=Q(low__lte=F("open"), open__lte=F("high")), name="quote_open_within_range"
            ),
            models.CheckConstraint(
                condition=Q(low__lte=F("close"), close__lte=F("high")), name="quote_close_within_range"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.instrument.symbol} {self.trade_date:%Y-%m-%d}: {self.close}"
