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
]
