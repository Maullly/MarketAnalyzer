from django.db import migrations


def shorten(apps, schema_editor):
    """Zamienia zbyt długie, wyliczone automatycznie krótkie nazwy na ticker; nazw zmienionych ręcznie nie rusza."""
    from market.naming import display_name_for, short_name

    Instrument = apps.get_model("market", "Instrument")
    for instrument in Instrument.objects.exclude(instrument_type="crypto"):
        if instrument.display_name == short_name(instrument.name)[:60]:
            new = display_name_for(instrument.name, instrument.symbol, instrument.instrument_type)
            if new != instrument.display_name:
                instrument.display_name = new
                instrument.save(update_fields=["display_name"])


class Migration(migrations.Migration):

    dependencies = [
        ("market", "0008_instrument_display_name"),
    ]

    operations = [
        migrations.RunPython(shorten, migrations.RunPython.noop),
    ]
