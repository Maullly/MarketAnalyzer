"""Punkt wejścia WSGI: udostępnia aplikację jako zmienną `application` dla serwera WWW."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "marketanalyzer.settings")

application = get_wsgi_application()
