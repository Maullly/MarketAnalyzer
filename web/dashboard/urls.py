from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.index, name="index"),
    path("instrument/<int:pk>/", views.instrument_detail, name="instrument_detail"),
]
