from django.shortcuts import render


def index(request):
    """Zwraca stronę startową aplikacji."""
    return render(request, "dashboard/index.html")
