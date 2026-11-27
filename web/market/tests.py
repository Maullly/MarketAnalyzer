import datetime
from decimal import Decimal

from django.db import IntegrityError
from django.test import TestCase

from .models import Alert, Instrument, IntradayQuote, Position, Quote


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


def ohlc(close):
    close = Decimal(close)
    return {"open": close, "high": close, "low": close, "close": close, "volume": Decimal(1), "source": "test"}


class AlertTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.aapl = Instrument.objects.create(symbol="AAPL", name="Apple", instrument_type="stock", currency="USD")
        Quote.objects.create(instrument=cls.aapl, trade_date=datetime.date(2026, 11, 24), **ohlc("200"))
        Quote.objects.create(instrument=cls.aapl, trade_date=datetime.date(2026, 11, 25), **ohlc("190"))

    def alert(self, condition, threshold):
        return Alert(instrument=self.aapl, condition=condition, threshold=Decimal(threshold))

    def test_conditions_compare_value_with_threshold(self):
        """Progi cenowe obejmują wartość równą progowi, a spadek porównuje zmianę z progiem ze znakiem minus."""
        cases = [
            (Alert.Condition.PRICE_ABOVE, "250", "250", True),
            (Alert.Condition.PRICE_ABOVE, "250", "249.99", False),
            (Alert.Condition.PRICE_BELOW, "180", "179", True),
            (Alert.Condition.RISE, "5", "4.9", False),
            (Alert.Condition.FALL, "5", "-5", True),
            (Alert.Condition.FALL, "5", "5", False),
        ]
        for condition, threshold, value, expected in cases:
            with self.subTest(condition=condition, value=value):
                self.assertEqual(self.alert(condition, threshold).is_met(Decimal(value)), expected)
        self.assertFalse(self.alert(Alert.Condition.PRICE_ABOVE, "1").is_met(None))

    def test_daily_change_and_description(self):
        """Zmiana dzienna liczona jest z dwóch ostatnich zamknięć, a opis zawiera próg bez zbędnych zer."""
        self.assertEqual(self.aapl.daily_change_pct(), Decimal(-5))
        self.assertEqual(self.alert(Alert.Condition.PRICE_ABOVE, "250.50").describe(), "cena co najmniej 250.5 USD")
        self.assertEqual(self.alert(Alert.Condition.FALL, "5").describe(), "spadek dzienny o co najmniej 5%")

    def test_messages_name_instrument_with_label_and_symbol(self):
        """Komunikaty o alercie i zakupie podają krótką nazwę razem z symbolem."""
        self.aapl.display_name = "Apple"
        alert = self.alert(Alert.Condition.PRICE_ABOVE, "250")
        self.assertEqual(str(alert), "Apple (AAPL): cena co najmniej 250 USD")
        position = Position(
            instrument=self.aapl, quantity=Decimal("0.5"), price=Decimal(200), bought_on=datetime.date.today()
        )
        self.assertEqual(str(position), "0.5 × Apple (AAPL) po 200 USD")

    def test_latest_close_prefers_newer_hourly_candle(self):
        """Najnowsza cena pochodzi ze świecy godzinowej z dnia ostatniego notowania dziennego, a starsza jest pomijana."""
        hour = datetime.datetime(2026, 11, 25, 15, tzinfo=datetime.UTC)
        IntradayQuote.objects.create(instrument=self.aapl, timestamp=hour, **ohlc("191"))
        self.assertEqual(self.aapl.latest_close().value, Decimal(191))
        IntradayQuote.objects.filter(instrument=self.aapl).update(timestamp=hour - datetime.timedelta(days=2))
        self.assertEqual(self.aapl.latest_close().value, Decimal(190))
