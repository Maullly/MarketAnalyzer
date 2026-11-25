"""Punkt wejścia ASGI: udostępnia aplikację jako zmienną `application` dla serwera asynchronicznego."""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "marketanalyzer.settings")

application = get_asgi_application()
