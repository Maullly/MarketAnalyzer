from django.contrib import admin

from .models import Alert, ExchangeRate, FetchRun, Instrument, IntradayQuote, Position, Quote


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


@admin.register(IntradayQuote)
class IntradayQuoteAdmin(admin.ModelAdmin):
    list_display = ["instrument", "timestamp", "open", "high", "low", "close", "volume", "source"]
    list_filter = ["instrument__instrument_type", "source"]
    search_fields = ["instrument__symbol"]
    date_hierarchy = "timestamp"
    list_select_related = ["instrument"]
    autocomplete_fields = ["instrument"]


@admin.register(FetchRun)
class FetchRunAdmin(admin.ModelAdmin):
    """Historia pobrań tylko do odczytu - wpisy tworzy wyłącznie collector."""

    list_display = ["started_at", "trigger", "status", "instruments_ok", "instruments_failed", "quotes_saved"]
    list_filter = ["trigger", "status"]
    date_hierarchy = "started_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Alert)
class AlertAdmin(admin.ModelAdmin):
    list_display = ["instrument", "condition", "threshold", "created_at", "triggered_at", "triggered_value"]
    list_filter = ["condition"]
    list_select_related = ["instrument"]
    autocomplete_fields = ["instrument"]


@admin.register(Position)
class PositionAdmin(admin.ModelAdmin):
    list_display = ["instrument", "quantity", "price", "bought_on"]
    list_select_related = ["instrument"]
    autocomplete_fields = ["instrument"]
    date_hierarchy = "bought_on"


@admin.register(ExchangeRate)
class ExchangeRateAdmin(admin.ModelAdmin):
    list_display = ["currency", "rate_date", "rate_pln", "fetched_at"]
    list_filter = ["currency"]
    date_hierarchy = "rate_date"
