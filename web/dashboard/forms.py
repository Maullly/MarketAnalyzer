from django import forms
from django.core.validators import RegexValidator
from market.models import Alert, Instrument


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


class AlertForm(forms.ModelForm):
    """Formularz alertu: aktywny instrument, warunek i dodatni próg (cena albo zmiana w procentach)."""

    class Meta:
        model = Alert
        fields = ["instrument", "condition", "threshold"]
        widgets = {"threshold": forms.NumberInput(attrs={"step": "any", "min": "0", "placeholder": "np. 250 albo 5"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["instrument"].queryset = Instrument.objects.filter(is_active=True).order_by("symbol")
        self.fields["instrument"].label_from_instance = lambda i: f"{i.symbol} ({i.currency})"

    def clean_threshold(self):
        threshold = self.cleaned_data["threshold"]
        if threshold <= 0:
            raise forms.ValidationError("Próg musi być większy od zera; kierunek wybierasz w warunku.")
        return threshold
