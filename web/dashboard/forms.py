from django import forms
from django.core.validators import RegexValidator
from django.utils import timezone
from market.models import Alert, Instrument, Position


def _instrument_choice(field: forms.ModelChoiceField) -> None:
    """Ustawia pole wyboru instrumentu: aktywne instrumenty według nazwy, opis z symbolem i walutą."""
    field.queryset = Instrument.objects.filter(is_active=True).order_by("display_name", "symbol")
    field.label_from_instance = lambda i: f"{i.label} ({i.symbol}, {i.currency})"
    field.empty_label = "– wybierz instrument –"


class AddInstrumentForm(forms.Form):
    """Formularz dodania instrumentu: symbol w zapisie dostawcy danych, typ i opcjonalnie krótka nazwa."""

    symbol = forms.CharField(
        label="Symbol",
        max_length=32,
        validators=[RegexValidator(r"^[A-Za-z0-9.\-^=]+$", "Dozwolone są litery, cyfry oraz znaki . - ^ =")],
        widget=forms.TextInput(attrs={"placeholder": "np. orlen, apple, bitcoin, CDR.WA", "autocomplete": "off"}),
    )
    instrument_type = forms.ChoiceField(label="Typ", choices=Instrument.Type.choices)
    # Krótką nazwę wypełnia wybór podpowiedzi; bez niej collector wylicza ją z nazwy od dostawcy.
    display_name = forms.CharField(required=False, max_length=60, widget=forms.HiddenInput)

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
        _instrument_choice(self.fields["instrument"])
        self.fields["condition"].choices = [("", "– wybierz warunek –"), *Alert.Condition.choices]

    def clean_threshold(self):
        threshold = self.cleaned_data["threshold"]
        if threshold <= 0:
            raise forms.ValidationError("Próg musi być większy od zera; kierunek wybierasz w warunku.")
        return threshold


class PositionForm(forms.ModelForm):
    """Formularz zakupu: aktywny instrument, dodatnia ilość i cena, data zakupu nie z przyszłości."""

    class Meta:
        model = Position
        fields = ["instrument", "quantity", "price", "bought_on"]
        widgets = {
            "quantity": forms.NumberInput(attrs={"step": "any", "min": "0", "placeholder": "np. 10 albo 0.05"}),
            "price": forms.NumberInput(attrs={"step": "any", "min": "0"}),
            "bought_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _instrument_choice(self.fields["instrument"])

    def clean(self):
        data = super().clean()
        for field in ("quantity", "price"):
            if data.get(field) is not None and data[field] <= 0:
                self.add_error(field, f"{self.fields[field].label.capitalize()} musi być większa od zera.")
        if data.get("bought_on") and data["bought_on"] > timezone.localdate():
            self.add_error("bought_on", "Data zakupu nie może być z przyszłości.")
        return data
