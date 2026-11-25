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
- Pandas (wskaźniki i statystyki)
- Plotly (interaktywne wykresy)
- źródła danych (bez klucza API): Binance (kryptowaluty), Yahoo Finance (akcje, także GPW)

## Aktualny stan

Etap 1 - szkielet projektu:

- [x] repozytorium, `.gitignore`, środowisko wirtualne
- [x] podstawowy projekt Django ze stroną startową
- [x] konfiguracja PostgreSQL, migracje Django, panel admina (`/admin/`)
- [x] modele danych: `Instrument` (akcja/kryptowaluta) i `Quote` (dzienne notowanie OHLCV)
      z ograniczeniami w bazie (unikalność instrument+dzień, spójność cen, nieujemny wolumen)
- [x] collector: pobieranie dziennych notowań z Binance i Yahoo Finance do PostgreSQL
- [x] analiza danych (Pandas) i wykresy (Plotly) w aplikacji `dashboard`

## Dashboard

| Strona | Zawartość |
|---|---|
| `/` przegląd | wybór instrumentów, tabela statystyk, porównanie wyników (start okresu = 100), korelacja dziennych stóp zwrotu, przycisk pobrania najnowszych danych |
| `/instrument/<id>/` | statystyki instrumentu, wykres świecowy albo liniowy ze średnimi SMA 20 i SMA 50, wolumen dzienny, pobranie danych tego instrumentu |
| `/instruments/` | dodawanie instrumentów (z automatycznym pobraniem roku historii), ukrywanie i usuwanie |

- Okres analizy (30, 90, 180, 365 dni) wybiera się przyciskami nad wykresami (parametr `?days=`).
- Wybór instrumentów na przeglądzie zapamiętuje sesja przeglądarki.
- Wykresy są po polsku (nazwy miesięcy, przecinek dziesiętny, podpowiedzi paska narzędzi) dzięki
  słownikowi `web/dashboard/static/dashboard/plotly-locale-pl.js`. Przy akcjach oś czasu pomija weekendy.
- Przyciski pobierania i dodawania uruchamiają collector jako osobny proces (`python -m collector ...`),
  więc collector pozostaje samodzielnym programem - strona WWW wywołuje go tak jak harmonogram zadań.
- Aplikacja nie ma logowania - przeznaczona jest do uruchamiania lokalnie.

Statystyki (`web/dashboard/analysis.py`):
- **zmiana 1D i w okresie** - względem poprzedniego i pierwszego zamknięcia w okresie,
- **zmienność roczna** - odchylenie standardowe dziennych stóp zwrotu × √252 dla akcji, × √365 dla kryptowalut,
- **maksymalne obsunięcie** - największy spadek ceny od wcześniejszego szczytu w okresie,
- **korelacja** - liczona tylko na dniach, w których notowane są wszystkie instrumenty
  (kryptowaluty mają też weekendy).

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
