from django import forms
from django.core.validators import RegexValidator
from market.models import Instrument


class AddInstrumentForm(forms.Form):
    """Formularz dodania instrumentu: symbol w zapisie dostawcy danych i typ instrumentu."""

    symbol = forms.CharField(
        label="Symbol",
        max_length=32,
        validators=[RegexValidator(r"^[A-Za-z0-9.\-^=]+$", "Dozwolone są litery, cyfry oraz znaki . - ^ =")],
        widget=forms.TextInput(attrs={"placeholder": "np. AAPL, CDR.WA, BTCUSDT", "autocomplete": "off"}),
    )
    instrument_type = forms.ChoiceField(label="Typ", choices=Instrument.Type.choices)

    def clean_symbol(self):
        return self.cleaned_data["symbol"].strip().upper()
