from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.index, name="index"),
    path("fetch/", views.fetch_quotes, name="fetch_quotes"),
    path("instrument/<int:pk>/", views.instrument_detail, name="instrument_detail"),
    path("instrument/<int:pk>/export.csv", views.export_quotes, name="export_quotes"),
    path("export/statystyki.csv", views.export_summary, name="export_summary"),
    path("instruments/", views.instrument_list, name="instrument_list"),
    path("instruments/add/", views.instrument_add, name="instrument_add"),
    path("instruments/<int:pk>/toggle/", views.instrument_toggle, name="instrument_toggle"),
    path("instruments/<int:pk>/delete/", views.instrument_delete, name="instrument_delete"),
    path("instruments/<int:pk>/rename/", views.instrument_rename, name="instrument_rename"),
    path("instruments/search/", views.instrument_search, name="instrument_search"),
    path("overview/<int:pk>/visibility/", views.overview_visibility, name="overview_visibility"),
    path("currency/", views.set_currency, name="set_currency"),
    path("portfolio/", views.portfolio, name="portfolio"),
    path("portfolio/add/", views.position_add, name="position_add"),
    path("portfolio/price/", views.position_price, name="position_price"),
    path("portfolio/<int:pk>/delete/", views.position_delete, name="position_delete"),
    path("portfolio/historia.csv", views.export_portfolio, name="export_portfolio"),
    path("alerts/", views.alert_list, name="alert_list"),
    path("alerts/add/", views.alert_add, name="alert_add"),
    path("alerts/<int:pk>/rearm/", views.alert_rearm, name="alert_rearm"),
    path("alerts/<int:pk>/delete/", views.alert_delete, name="alert_delete"),
]
