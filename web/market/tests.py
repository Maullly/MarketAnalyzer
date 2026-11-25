import datetime
from decimal import Decimal

from django.db import IntegrityError
from django.test import TestCase

from .models import Instrument, Quote


class QuoteConstraintTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.btc = Instrument.objects.create(
            symbol="BTC-USD", name="Bitcoin", instrument_type=Instrument.Type.CRYPTO, currency="USD"
        )

    def quote(self, **overrides):
        values = {
            "instrument": self.btc,
            "trade_date": datetime.date(2026, 11, 24),
            "open": Decimal("100"),
            "high": Decimal("110"),
            "low": Decimal("90"),
            "close": Decimal("105"),
            "volume": Decimal("1.5"),
            "source": "test",
        }
        values.update(overrides)
        return Quote(**values)

    def test_valid_quote_is_saved(self):
        """Poprawne notowanie zapisuje się i zachowuje osiem miejsc po przecinku."""
        self.quote(low=Decimal("0.00000001")).save()
        self.assertEqual(Quote.objects.get().low, Decimal("0.00000001"))

    def test_duplicate_instrument_date_is_rejected(self):
        """Drugie notowanie tego samego instrumentu z tego samego dnia narusza unikalność."""
        self.quote().save()
        with self.assertRaises(IntegrityError):
            self.quote().save()

    def test_close_above_high_is_rejected(self):
        """Cena zamknięcia powyżej maksimum dnia narusza ograniczenie w bazie."""
        with self.assertRaises(IntegrityError):
            self.quote(close=Decimal("120")).save()

    def test_negative_volume_is_rejected(self):
        """Ujemny wolumen narusza ograniczenie w bazie."""
        with self.assertRaises(IntegrityError):
            self.quote(volume=Decimal("-1")).save()


class InstrumentConstraintTests(TestCase):
    def test_same_symbol_and_type_is_rejected(self):
        """Ten sam symbol i typ instrumentu może wystąpić tylko raz."""
        Instrument.objects.create(symbol="AAPL", name="Apple", instrument_type=Instrument.Type.STOCK, currency="USD")
        with self.assertRaises(IntegrityError):
            Instrument.objects.create(
                symbol="AAPL", name="Apple Inc.", instrument_type=Instrument.Type.STOCK, currency="USD"
            )
