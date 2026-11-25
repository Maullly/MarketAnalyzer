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
│   ├── market/           # modele danych: Instrument, Quote (wspólne z collectorem)
│   └── dashboard/        # aplikacja: analiza i wizualizacja
├── requirements.txt
├── .env.example          # wzór konfiguracji lokalnej
└── README.md
```

## Technologie

- Python 3.12
- Django
- PostgreSQL 18 (sterownik `psycopg` 3)
- Pandas *(kolejny etap)*
- Plotly lub Matplotlib *(kolejny etap)*
- źródła danych (bez klucza API): Binance (kryptowaluty), Yahoo Finance (akcje, także GPW)

## Aktualny stan

Etap 1 - szkielet projektu:

- [x] repozytorium, `.gitignore`, środowisko wirtualne
- [x] podstawowy projekt Django ze stroną startową
- [x] konfiguracja PostgreSQL, migracje Django, panel admina (`/admin/`)
- [x] modele danych: `Instrument` (akcja/kryptowaluta) i `Quote` (dzienne notowanie OHLCV)
      z ograniczeniami w bazie (unikalność instrument+dzień, spójność cen, nieujemny wolumen)
- [x] collector: pobieranie dziennych notowań z Binance i Yahoo Finance do PostgreSQL
- [ ] analiza danych (Pandas) i wykresy

## Collector

Pobiera dzienne notowania OHLCV i zapisuje je w tabelach aplikacji `market` (przez Django ORM).

| Typ instrumentu | Źródło | Przykładowe symbole |
|---|---|---|
| `crypto` | Binance, publiczne API | `BTCUSDT`, `ETHUSDT` |
| `stock`  | Yahoo Finance, endpoint wykresów (nieoficjalny) | `AAPL`, `MSFT`, `CDR.WA`, `PKO.WA` |

```powershell
python -m collector add BTCUSDT --type crypto     # nazwa, waluta i giełda pobierane z API
python -m collector add CDR.WA --type stock
python -m collector fetch                         # wszystkie aktywne instrumenty
python -m collector fetch --symbol AAPL --days 30 # wybrane symbole, ostatnie 30 dni
python -m collector list                          # instrumenty i liczba notowań
```

- Pierwsze pobranie obejmuje rok wstecz, kolejne zaczynają od ostatniego zapisanego dnia.
  Ten dzień jest pobierany ponownie, bo mógł zostać zapisany w trakcie sesji.
- Notowanie z istniejącym dniem jest nadpisywane, a notowanie niespójne (np. zamknięcie powyżej
  maksimum) pomijane z ostrzeżeniem.
- Błąd jednego instrumentu nie przerywa pozostałych. Kod wyjścia 1 oznacza, że coś się nie udało,
  co przyda się przy uruchamianiu z Harmonogramu zadań Windows.

## Uruchomienie środowiska developerskiego (Windows)

```powershell
# 1. środowisko wirtualne i zależności
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt

# 2. konfiguracja lokalna
copy .env.example .env      # uzupełnij DJANGO_SECRET_KEY i POSTGRES_PASSWORD

# 3. baza danych (PostgreSQL musi działać na localhost:5432)
#    jednorazowo, jako superużytkownik postgres (psql lub pgAdmin):
#      CREATE ROLE marketanalyzer LOGIN CREATEDB PASSWORD '<hasło z .env>';
#      CREATE DATABASE marketanalyzer OWNER marketanalyzer ENCODING 'UTF8';
python web\manage.py migrate
python web\manage.py createsuperuser   # konto do panelu /admin/

# 4. serwer Django
python web\manage.py runserver
# -> http://127.0.0.1:8000/

# 5. testy (collector + aplikacje Django; tworzą tymczasową bazę test_marketanalyzer)
python -m django test collector market dashboard --pythonpath web --settings marketanalyzer.settings

# 6. collector - patrz sekcja "Collector"
python -m collector fetch
```

Klucz `DJANGO_SECRET_KEY` można wygenerować poleceniem:

```powershell
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```
