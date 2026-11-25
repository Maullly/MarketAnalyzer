from django.contrib import admin

from .models import Instrument, Quote


@admin.register(Instrument)
class InstrumentAdmin(admin.ModelAdmin):
    list_display = ["symbol", "name", "instrument_type", "currency", "exchange", "is_active"]
    list_filter = ["instrument_type", "is_active", "currency"]
    search_fields = ["symbol", "name"]


@admin.register(Quote)
class QuoteAdmin(admin.ModelAdmin):
    list_display = ["instrument", "trade_date", "open", "high", "low", "close", "volume", "source"]
    list_filter = ["instrument__instrument_type", "source"]
    search_fields = ["instrument__symbol"]
    date_hierarchy = "trade_date"
    list_select_related = ["instrument"]
    autocomplete_fields = ["instrument"]
