from django.shortcuts import render


def index(request):
    """Strona startowa - na razie tylko szkielet."""
    return render(request, "dashboard/index.html")
