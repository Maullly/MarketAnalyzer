# MarketAnalyzer

Projekt studencki: **„Pobieranie, przechowywanie i analiza danych rynków finansowych z wykorzystaniem języka Python”**.

## Architektura (docelowa)

```
zewnętrzne API finansowe ──► collector ──► PostgreSQL ──► aplikacja Django (web) ──► analiza i wykresy
```

Projekt składa się z dwóch niezależnych części:

| Część        | Katalog      | Odpowiedzialność                                                    |
|--------------|--------------|---------------------------------------------------------------------|
| `collector`  | `collector/` | pobieranie notowań (akcje, kryptowaluty) z API i zapis do PostgreSQL |
| aplikacja web| `web/`       | odczyt zapisanych danych, analiza (Pandas) i wizualizacja (Plotly)   |

Obie części łączy tylko baza danych - collector może działać niezależnie od serwera WWW
(np. uruchamiany cyklicznie).

```
MarketAnalyzer/
├── collector/            # program pobierający dane (python -m collector)
├── web/                  # projekt Django
│   ├── manage.py
│   ├── marketanalyzer/   # konfiguracja projektu (settings, urls, wsgi/asgi)
│   └── dashboard/        # aplikacja: analiza i wizualizacja
├── requirements.txt
├── .env.example          # wzór konfiguracji lokalnej
└── README.md
```

## Technologie

- Python 3.12
- Django
- PostgreSQL *(kolejny etap)*
- Pandas *(kolejny etap)*
- Plotly lub Matplotlib *(kolejny etap)*
- zewnętrzne API z danymi giełdowymi i kryptowalutami *(kolejny etap)*

## Aktualny stan

Etap 1 - szkielet projektu:

- [x] repozytorium, `.gitignore`, środowisko wirtualne
- [x] podstawowy projekt Django ze stroną startową
- [x] szkielet pakietu `collector`
- [ ] konfiguracja PostgreSQL
- [ ] modele danych
- [ ] integracja z API finansowym
- [ ] analiza danych (Pandas) i wykresy

## Uruchomienie środowiska developerskiego (Windows)

```powershell
# 1. środowisko wirtualne i zależności
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt

# 2. konfiguracja lokalna
copy .env.example .env      # uzupełnij DJANGO_SECRET_KEY

# 3. serwer Django
python web\manage.py runserver
# -> http://127.0.0.1:8000/

# 4. testy
python web\manage.py test dashboard

# 5. collector (na razie tylko szkielet)
python -m collector
```

Klucz `DJANGO_SECRET_KEY` można wygenerować poleceniem:

```powershell
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```
