# MarketAnalyzer – dokumentacja projektu

**Temat:** Pobieranie, przechowywanie i analiza danych rynków finansowych z wykorzystaniem języka Python

**Repozytorium:** https://github.com/Maullly/MarketAnalyzer

## Spis treści

1. [Cel i zakres projektu](#1-cel-i-zakres-projektu)
2. [Architektura](#2-architektura)
3. [Źródła danych](#3-źródła-danych)
4. [Pobieranie danych – collector](#4-pobieranie-danych--collector)
5. [Baza danych](#5-baza-danych)
6. [Analiza danych](#6-analiza-danych)
7. [Aplikacja WWW](#7-aplikacja-www)
8. [Struktura kodu](#8-struktura-kodu) – [mapa funkcji](#81-gdzie-co-znaleźć--najważniejsze-funkcje),
   [jak działają kluczowe funkcje](#82-jak-działają-kluczowe-funkcje)
9. [Testy](#9-testy)
10. [Uruchomienie](#10-uruchomienie)
11. [Decyzje projektowe](#11-decyzje-projektowe)
12. [Ograniczenia](#12-ograniczenia)
13. [Słowniczek](#13-słowniczek)

---

## 1. Cel i zakres projektu

Celem projektu jest aplikacja, która:

- **pobiera** notowania akcji, indeksów giełdowych i kryptowalut z publicznych API,
- **przechowuje** je w relacyjnej bazie danych PostgreSQL,
- **analizuje** je (statystyki, wskaźniki techniczne, porównania) przy użyciu biblioteki Pandas,
- **prezentuje** wyniki w aplikacji WWW (Django) na interaktywnych wykresach (Plotly).

Dodatkowo aplikacja pozwala prowadzić prosty **portfel inwestycyjny**, ustawiać **alerty cenowe**,
przeliczać ceny na wybraną **walutę** po kursach NBP i **eksportować** dane do CSV.

Aplikacja jest przeznaczona do uruchamiania lokalnie, na komputerze użytkownika.

**Technologie:**

| Technologia | Zastosowanie |
|---|---|
| Python 3.12 | język całego projektu |
| requests | zapytania HTTP do API |
| PostgreSQL 18 + psycopg 3 | baza danych i sterownik |
| Django | aplikacja WWW, modele bazy (ORM), migracje |
| Pandas | obliczenia: stopy zwrotu, wskaźniki, statystyki |
| Plotly | interaktywne wykresy w przeglądarce |
| Harmonogram zadań Windows | automatyczne, codzienne pobieranie danych |

### 1.1. Użyte biblioteki

Biblioteki zewnętrzne (z `requirements.txt`, instalowane poleceniem `pip install -r requirements.txt`):

| Biblioteka | Wersja | Do czego służy w projekcie | Gdzie |
|---|---|---|---|
| **Django** | 6.1.3 | framework WWW: adresy stron, widoki, szablony HTML, formularze; ORM, czyli praca z bazą przez klasy Pythona zamiast pisania SQL; migracje tworzące tabele; panel admina | `web/` |
| **psycopg** (binary) | 3.3.9 | sterownik, przez który Django łączy się z PostgreSQL | konfiguracja w `web/marketanalyzer/settings.py` |
| **requests** | 2.34.2 | wysyłanie zapytań HTTP do API Binance, Yahoo i NBP | `collector/providers/base.py` |
| **pandas** | 3.1.1 | tabele danych (`DataFrame`) i obliczenia: stopy zwrotu, średnie kroczące, RSI, MACD, wstęgi Bollingera, korelacja, beta, portfel | `web/dashboard/analysis.py` |
| **plotly** | 7.2.0 | interaktywne wykresy (świecowe, liniowe, słupkowe) generowane w Pythonie i wyświetlane w przeglądarce | `web/dashboard/charts.py` |
| **python-dotenv** | 1.2.4 | wczytanie danych dostępowych do bazy z pliku `.env`, żeby hasło nie trafiło do kodu ani repozytorium | `web/marketanalyzer/settings.py` |

Moduły z biblioteki standardowej Pythona (nie trzeba ich instalować):

| Moduł | Do czego służy |
|---|---|
| `decimal` | dokładne liczby dziesiętne dla cen (bez błędów zaokrągleń liczb zmiennoprzecinkowych) |
| `datetime`, `zoneinfo` | daty i godziny notowań, strefy czasowe giełd |
| `dataclasses` | proste klasy na dane, np. świeca `Bar` |
| `argparse` | polecenia collectora w konsoli (`add`, `fetch`, `list`, `search`) |
| `logging` | log collectora (konsola i plik `logs/collector.log`) |
| `subprocess` | uruchamianie collectora jako osobnego procesu po kliknięciu przycisku na stronie |
| `json` | odczyt odpowiedzi wyszukiwarki uruchamianej przez stronę |
| `unittest` (przez Django) | testy automatyczne |

Po stronie przeglądarki biblioteka Plotly.js jest ładowana z serwera `cdn.plot.ly`
w wersji zgodnej z pakietem `plotly`.

---

## 2. Architektura

```mermaid
flowchart LR
    A["API<br/>Binance, Yahoo, NBP"] --> B["collector<br/>(Python)"]
    B -->|zapis| C[("PostgreSQL")]
    C -->|odczyt| D["aplikacja Django<br/>Pandas + Plotly"]
    D --> E["przeglądarka"]
    H["Harmonogram Windows<br/>codziennie 23:00"] -.-> B
    D -.->|"przycisk „Pobierz”"| B
```

Projekt składa się z dwóch niezależnych programów, które łączy tylko baza danych:

| Część | Katalog | Odpowiedzialność |
|---|---|---|
| **collector** | `collector/` | pobiera notowania i kursy walut z API, sprawdza je i zapisuje do bazy, sprawdza alerty |
| **aplikacja WWW** | `web/` | czyta dane z bazy, liczy statystyki i wskaźniki, rysuje wykresy, obsługuje portfel i alerty |

Dzięki takiemu podziałowi:

- dane mogą pobierać się automatycznie (np. w nocy), nawet gdy strona WWW jest wyłączona,
- błąd albo zmiana jednego API nie wpływa na działanie strony,
- strona WWW nie importuje kodu collectora. Przycisk „Pobierz najnowsze dane” uruchamia collector
  jako osobny proces, dokładnie tak samo jak harmonogram zadań.

---

## 3. Źródła danych

Wszystkie źródła są darmowe i nie wymagają klucza API ani rejestracji.

| Dane | Źródło | Typ instrumentu | Przykładowe symbole |
|---|---|---|---|
| kryptowaluty | Binance – publiczne API giełdy | `crypto` | `BTCUSDT`, `ETHUSDT` |
| akcje | Yahoo Finance – endpoint wykresów | `stock` | `AAPL`, `NVDA`, `CDR.WA`, `PKN.WA` |
| indeksy | Yahoo Finance – endpoint wykresów | `index` | `^GSPC` (S&P 500), `^NDX` (NASDAQ-100) |
| kursy walut | NBP – średnie kursy z tabeli A | – | `USD`, `EUR` |

Pobierane są **świece OHLCV** – dla każdego dnia (albo godziny): cena otwarcia, maksimum,
minimum, zamknięcia i wolumen. Opis pojęć i zapisu symboli jest w [słowniczku](#13-słowniczek).

Yahoo Finance nie udostępnia historii polskich indeksów (WIG20, WIG), dlatego jako punkt odniesienia
dla spółek z GPW służy fundusz **Beta ETF WIG20TR** (`ETFBW20TR.WA`), który odwzorowuje WIG20.

---

## 4. Pobieranie danych – collector

### 4.1. Zasada działania

Każde API to adres internetowy, pod który collector wysyła zapytanie HTTP GET (biblioteka `requests`).
Serwer odsyła dane w formacie **JSON**, który Python zamienia na listy i słowniki.

Każde API zwraca dane w innym układzie, dlatego dla każdego jest osobny moduł („provider”)
w `collector/providers/`. Provider zamienia odpowiedź na wspólny format – obiekt `Bar`
(świeca OHLCV). Dzięki temu dalsza część programu nie zależy od tego, skąd pochodzą dane,
a dodanie nowego źródła wymaga tylko nowego providera.

Wspólna funkcja `get_json()` (`collector/providers/base.py`) wysyła zapytanie z limitem czasu
20 sekund. Błąd sieci, błąd HTTP (np. 404) albo odpowiedź, która nie jest JSON-em, zamienia na
wyjątek `ProviderError`.

### 4.2. Binance

```
GET https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=1d&startTime=1733011200000&limit=1000
```

Parametry: para (`symbol`), interwał (`1d` – dzienne, `1h` – godzinowe), początek okresu
w milisekundach (`startTime`) i maksymalna liczba świec (`limit`, najwyżej 1000).
Odpowiedź to lista świec, każda jako lista wartości:

```json
[[1733011200000, "96407.99", "97836.00", "95693.70", "97185.18", "14931.94", ...], ...]
```

Kolejno: czas otwarcia, open, high, low, close, wolumen. Gdy przyjdzie pełne 1000 świec,
collector pyta ponownie od następnej świecy, aż pobierze wszystkie (stronicowanie).

### 4.3. Yahoo Finance

```
GET https://query1.finance.yahoo.com/v8/finance/chart/AAPL?interval=1d&period1=1733011200&period2=1764547200
```

Symbol jest częścią adresu, a okres podawany jest w sekundach (`period1`, `period2`).
Odpowiedź zawiera osobno listę czasów i osobne listy cen:

```json
{"timestamp": [1733149800, 1733236200],
 "indicators": {"quote": [{"open": [237.27, 239.81], "close": [239.59, 242.65], ...}]},
 "meta": {"currency": "USD", "exchangeTimezoneName": "America/New_York", ...}}
```

Collector łączy te listy po kolei w świece. Dni z brakującą wartością (`null`) pomija,
ceny zaokrągla do 4 miejsc po przecinku, a datę liczy w strefie czasowej giełdy. Z Yahoo korzysta
też wyszukiwarka instrumentów przy dodawaniu (`/v1/finance/search?q=orlen`).

### 4.4. NBP

```
GET https://api.nbp.pl/api/exchangerates/rates/a/usd/2026-09-01/2026-11-29/?format=json
```

```json
{"code": "USD", "rates": [{"effectiveDate": "2026-09-01", "mid": 3.6512}, ...]}
```

Z odpowiedzi brana jest data i średni kurs (`mid`) w złotych. API przyjmuje najwyżej 93 dni
w jednym zapytaniu, więc dłuższy okres dzielony jest na części po 90 dni.

*Liczby w przykładowych odpowiedziach są poglądowe.*

### 4.5. Przetwarzanie i zapis (`collector/service.py`)

Dla każdego aktywnego instrumentu funkcja `collect()`:

1. **Ustala początek okresu** – od ostatniego zapisanego dnia, a dla nowego instrumentu rok wstecz
   (świece godzinowe: 60 dni). Ostatni dzień pobierany jest ponownie, bo mógł zostać zapisany
   w trakcie sesji.
2. **Wybiera dostawcę** według typu instrumentu (kryptowaluta → Binance, akcja i indeks → Yahoo).
3. **Wykrywa split** – jeśli cena ponownie pobranego dnia różni się od zapisanej o ponad połowę,
   dostawca przeliczył historię (np. po podziale akcji) i collector pobiera ją od nowa.
4. **Odrzuca niespójne świece** (np. zamknięcie powyżej maksimum) z ostrzeżeniem w logu.
5. **Zapisuje świece jednym zapytaniem** (`bulk_create`); notowanie z istniejącym dniem jest
   nadpisywane, a nie dublowane.

Po notowaniach pobierane są kursy NBP i sprawdzane alerty cenowe. Każde uruchomienie zapisywane
jest w historii pobrań (`FetchRun`). Błąd jednego instrumentu nie przerywa pobierania pozostałych.

### 4.6. Uruchamianie

| Sposób | Opis |
|---|---|
| Harmonogram zadań Windows | codziennie o 23:00 (po zamknięciu GPW i giełd w USA), skrypt `scripts/schedule.ps1` |
| przycisk na stronie | „Pobierz najnowsze dane” na przeglądzie albo stronie instrumentu |
| konsola | `python -m collector fetch` |

Inne polecenia collectora: `add` (dodanie instrumentu), `list` (lista instrumentów z liczbą
notowań), `search` (wyszukiwanie instrumentów po nazwie).

---

## 5. Baza danych

Lokalny PostgreSQL, tabele tworzone przez migracje Django na podstawie modeli z `web/market/models.py`.

| Model | Zawartość |
|---|---|
| `Instrument` | symbol, nazwa, krótka nazwa, typ (akcja / indeks / kryptowaluta), waluta, giełda, czy aktywny |
| `Quote` | notowania dzienne: instrument, data, open, high, low, close, wolumen, źródło |
| `IntradayQuote` | notowania godzinowe: jak wyżej, z początkiem świecy w UTC |
| `ExchangeRate` | średnie kursy NBP: waluta, data, kurs w PLN |
| `Position` | zakupy w portfelu: instrument, ilość, cena, data zakupu |
| `Alert` | alerty cenowe: instrument, warunek, próg, data i wartość wyzwolenia |
| `FetchRun` | historia pobrań: początek, koniec, wynik, liczba zapisanych notowań, błędy |

Poprawność danych pilnują ograniczenia w samej bazie:

- jedno notowanie na instrument i dzień (albo godzinę),
- ceny spójne: minimum ≤ otwarcie ≤ maksimum oraz minimum ≤ zamknięcie ≤ maksimum,
- nieujemne ceny i wolumen.

Ceny przechowywane są jako `Decimal` (dokładne liczby dziesiętne), a nie liczby zmiennoprzecinkowe,
żeby nie tracić dokładności.

---

## 6. Analiza danych

Obliczenia są w `web/dashboard/analysis.py`. Dane z bazy trafiają do tabeli Pandas (`DataFrame`),
na której liczone są statystyki i wskaźniki.

| Miara | Opis |
|---|---|
| zmiana 1D i w okresie | zmiana ceny względem poprzedniego i pierwszego zamknięcia w okresie |
| zmienność roczna | odchylenie standardowe dziennych stóp zwrotu × √252 (akcje) albo × √365 (kryptowaluty) |
| maksymalne obsunięcie | największy spadek ceny od wcześniejszego szczytu w okresie |
| SMA 20 i SMA 50 | średnie kroczące z 20 i 50 świec |
| RSI 14 | wskaźnik siły względnej, metoda Wildera |
| wstęgi Bollingera (20, 2σ) | SMA 20 ± 2 odchylenia standardowe |
| MACD (12, 26, 9) | różnica średnich wykładniczych z 12 i 26 świec, linia sygnału i histogram |
| porównanie z indeksem | zwrot instrumentu i indeksu, beta i korelacja |
| korelacja instrumentów | korelacja dziennych stóp zwrotu na przeglądzie |
| portfel | koszt, bieżąca wartość, wynik i historia wartości w czasie |

Wskaźniki liczone są z zapasem 150 świec przed początkiem wykresu, żeby ich wartości zgadzały się
z liczonymi na pełnej historii. Przy wybranej walucie wyświetlania ceny są najpierw przeliczane
po kursie NBP z dnia notowania, a dopiero potem liczone są statystyki.

Wykresy (`web/dashboard/charts.py`, Plotly) są interaktywne: można je przybliżać i najeżdżać
na punkty, a opisy są po polsku.

---

## 7. Aplikacja WWW

| Strona | Zawartość |
|---|---|
| **Przegląd** (`/`) | tabela statystyk instrumentów, porównanie wyników (start okresu = 100), korelacja, przycisk pobrania danych, eksport CSV |
| **Instrument** (`/instrument/<id>/`) | statystyki, wykres świecowy albo liniowy ze średnimi i wstęgami Bollingera, RSI, MACD, wolumen, porównanie z indeksem; świece dzienne albo godzinowe; dodanie do portfela i alertu |
| **Instrumenty** (`/instruments/`) | dodawanie instrumentów z podpowiedziami (np. „orlen” → `PKN.WA`), zmiana nazwy, ukrywanie, usuwanie |
| **Portfel** (`/portfolio/`) | dodawanie zakupów (cena podpowiadana z wybranego dnia), wartość, wynik, udział pozycji, wykres wartości w czasie |
| **Alerty** (`/alerts/`) | alerty „cena co najmniej / co najwyżej” i „wzrost / spadek dzienny o X%” |

Funkcje wspólne:

- **okres analizy** – przyciski 30, 90, 180 i 365 dni albo dowolna liczba dni wpisana ręcznie (7–3650,
  dla świec godzinowych 1–730). Gdy zapisane notowania nie sięgają początku okresu, strona proponuje
  przycisk pobrania dłuższej historii,
- **waluta wyświetlania** – waluty notowań albo PLN, USD, EUR, przeliczane po kursach NBP,
- **eksport do CSV** – wersja dla Excela (średnik, przecinek dziesiętny) i standardowa,
- **komunikaty** o wyniku pobierania i wyzwolonych alertach.

---

## 8. Struktura kodu

```
MarketAnalyzer/
├── collector/                 program pobierający dane
│   ├── providers/             klienci API: base.py, binance.py, yahoo.py, nbp.py
│   ├── service.py             logika pobierania, sprawdzanie i zapis do bazy, alerty
│   ├── search.py              wyszukiwanie instrumentów
│   └── __main__.py            polecenia konsoli: add, fetch, list, search
├── web/                       projekt Django
│   ├── marketanalyzer/        konfiguracja (settings, urls)
│   ├── market/                modele bazy danych
│   └── dashboard/             strony WWW
│       ├── analysis.py        obliczenia (Pandas)
│       ├── charts.py          wykresy (Plotly)
│       ├── views.py           widoki – łączą analizę z wykresami i szablonami
│       ├── exports.py         eksport CSV
│       ├── collector_runner.py  uruchamianie collectora z przycisku
│       └── templates/         szablony HTML
├── scripts/schedule.ps1       harmonogram zadań Windows
├── docs/                      dokumentacja
└── requirements.txt           zależności i instrukcja uruchomienia
```

Zasady podziału:

- `collector/providers` nie zależy od Django – można go testować i używać osobno,
- modele danych są tylko w aplikacji `market`; collector do nich zapisuje, a `dashboard` z nich czyta,
- w `dashboard` obliczenia, wykresy i widoki są w osobnych plikach.

### 8.1. Gdzie co znaleźć – najważniejsze funkcje

Krótka mapa kodu: w którym pliku szukać danej rzeczy i co robią kluczowe funkcje.
Każda funkcja ma w kodzie docstring z dokładnym opisem.

**Pobieranie danych – `collector/`**

| Plik | Funkcja / klasa | Co robi |
|---|---|---|
| `__main__.py` | `main`, `build_parser` | wejście programu: polecenia `add`, `fetch`, `list`, `search` |
| | `cmd_fetch` | pobiera notowania wszystkich aktywnych instrumentów, kursy NBP, sprawdza alerty, zapisuje przebieg (`FetchRun`) |
| `providers/base.py` | `Bar`, `IntradayBar` | wspólna świeca OHLCV (dzienna / godzinowa), niezależna od API |
| | `Provider` | kontrakt dostawcy: `describe`, `daily_bars`, `hourly_bars` |
| | `get_json` | zapytanie GET; każdy błąd zamienia na `ProviderError` |
| `providers/binance.py` | `BinanceProvider` | świece krypto z Binance (stronicowanie po 1000) |
| `providers/yahoo.py` | `YahooProvider` | akcje i indeksy z Yahoo, wyszukiwanie spółek |
| `providers/nbp.py` | `NbpProvider.rates` | średnie kursy walut z NBP (zapytania po 90 dni) |
| `service.py` | `add_instrument` | tworzy instrument na podstawie opisu z API |
| | `resolve_start` | od kiedy pobierać: rok wstecz albo od ostatniego zapisanego dnia |
| | `collect` | pobiera świece, odrzuca błędne, zapisuje (nadpisuje istniejące dni) |
| | `check_alerts` | wyzwala alerty, których warunek jest spełniony |
| | `collect_rates` | pobiera i zapisuje kursy NBP |
| `search.py` | `search` | podpowiedzi do formularza dodania instrumentu |

**Baza danych – `web/market/models.py`**

| Model | Co przechowuje |
|---|---|
| `Instrument` | spółka / indeks / krypto; metody `latest_close`, `close_on`, `daily_change_pct` |
| `Quote`, `IntradayQuote` | notowania dzienne i godzinowe (OHLCV) |
| `FetchRun` | historia uruchomień pobierania i ich wynik |
| `Alert` | warunek cenowy; `is_met`, `trigger`, `rearm` |
| `Position` | zakup do portfela (ilość, cena, data) |
| `ExchangeRate` | kurs waluty z NBP z danego dnia |

**Obliczenia – `web/dashboard/analysis.py`**

| Funkcja | Co robi |
|---|---|
| `quotes_frame`, `intraday_frame` | czyta notowania z bazy do tabeli Pandas i dolicza wskaźniki |
| `with_indicators` | dopisuje stopę zwrotu, SMA 20/50, RSI, Bollingera, MACD |
| `rsi`, `macd`, `bollinger_bands`, `max_drawdown` | pojedyncze wskaźniki |
| `summarize` | statystyki okresu (zmiana, zmienność, maks. spadek…) → `Summary` |
| `normalized`, `returns_correlation` | porównanie wyników (start = 100) i macierz korelacji |
| `compare_with_benchmark`, `default_benchmark` | porównanie z indeksem, beta |
| `in_currency`, `fx_factors` | przeliczanie cen na PLN / USD / EUR po kursach NBP |
| `portfolio`, `portfolio_history` | portfel: wartość, zysk / strata, historia dzienna |

**Wykresy – `web/dashboard/charts.py`**

| Funkcja | Wykres |
|---|---|
| `price_chart` | świece albo linia + SMA + Bollinger |
| `rsi_chart`, `macd_chart`, `volume_chart` | wskaźniki pod wykresem ceny |
| `benchmark_chart`, `comparison_chart` | porównanie instrumentów (start = 100) |
| `correlation_chart` | mapa cieplna korelacji |
| `portfolio_chart` | wartość portfela na tle kosztu |

**Strony – `web/dashboard/views.py`** (adresy w `urls.py`)

| Widok | Adres | Strona |
|---|---|---|
| `index` | `/` | przegląd |
| `instrument_detail` | `/instrument/<id>/` | analiza jednego instrumentu |
| `instrument_list`, `instrument_add`, `instrument_search` | `/instruments/` | lista i dodawanie instrumentów |
| `portfolio`, `position_add` | `/portfolio/` | portfel |
| `alert_list`, `alert_add` | `/alerts/` | alerty |
| `fetch_quotes` | `/fetch/` | przycisk „Pobierz” |
| `export_quotes`, `export_summary`, `export_portfolio` | `…csv` | eksport CSV |

**Pozostałe pliki `web/dashboard/`**

| Plik | Co robi |
|---|---|
| `collector_runner.py` | `run_collector` uruchamia collector jako osobny proces i czyta jego log |
| `exports.py` | budowanie tabel i plików CSV |
| `forms.py` | formularze: instrument, alert, zakup (z walidacją) |
| `context_processors.py` | waluta wyświetlania i liczba alertów na każdej stronie |
| `templatetags/market_format.py` | formatowanie liczb w szablonach (cena, %, kwota) |
| `templates/dashboard/` | szablony HTML stron |

**Przykład – co się dzieje po kliknięciu „Pobierz”:**
`views.fetch_quotes` → `collector_runner.run_collector` → proces `python -m collector fetch`
→ `cmd_fetch` → `service.collect` → provider (Binance / Yahoo) → zapis `Quote` w bazie
→ `service.check_alerts` → komunikaty wracają na stronę.

**Przykład – otwarcie strony instrumentu:**
`views.instrument_detail` → `analysis.quotes_frame` (dane + wskaźniki) → `analysis.summarize`
→ `charts.price_chart`, `rsi_chart`, … → szablon `instrument_detail.html`.

### 8.2. Jak działają kluczowe funkcje

**Pobieranie (`collector/`)**

| Funkcja | Jak działa |
|---|---|
| `cmd_fetch` | dla każdego aktywnego instrumentu wywołuje `collect` (świece dzienne i godzinowe), potem pobiera kursy NBP i sprawdza alerty; cały przebieg zapisuje w `FetchRun`. Błąd jednego instrumentu nie przerywa pobierania pozostałych |
| `collect` | `resolve_start` → provider → odrzucenie niespójnych świec → zapis `bulk_create(update_conflicts=True)`, czyli w SQL `INSERT … ON CONFLICT DO UPDATE` (upsert): istniejący dzień jest nadpisywany, a nie dublowany. Gdy ponownie pobrana cena różni się od zapisanej o ponad 50%, uznaje to za split i pobiera całą historię od nowa (`_rescaled`) |
| `resolve_start` | pierwszy raz rok wstecz (godzinowe – 60 dni), potem od ostatniego zapisanego dnia, który pobierany jest ponownie, bo mógł zostać zapisany w trakcie sesji |
| providery | każdy ma te same metody `describe`, `daily_bars`, `hourly_bars` (kontrakt `Provider`), więc `collect` nie wie, z którego API korzysta. Binance pobiera stronami po 1000 świec (`_klines`), NBP okresami po 90 dni |
| `Bar`, `is_consistent` | wspólna świeca OHLCV; `is_consistent` sprawdza te same warunki co ograniczenia w bazie |
| `get_json` | jedno miejsce na zapytania HTTP: limit czasu 20 s, nagłówek User-Agent, każdy błąd sieci, HTTP albo JSON-a zamieniany na `ProviderError` |
| `check_alerts` | dla oczekujących alertów bierze bieżącą cenę albo zmianę dzienną i wyzwala te, których warunek jest spełniony (`Alert.trigger`) |

**Baza (`web/market/models.py`)**

| Element | Jak działa |
|---|---|
| `Instrument.latest_close` | ostatnia cena: ze świecy godzinowej, a gdy jej nie ma – z dziennej |
| `Instrument.close_on` | zamknięcie z danego dnia albo ostatniego wcześniejszego (podpowiedź ceny zakupu) |
| `Quote`, `IntradayQuote` | wspólna klasa bazowa `OhlcvFields`; ceny jako `Decimal` z 8 miejscami po przecinku, bo kryptowaluty bywają warte ułamki centa |
| `Alert` | `is_met` sprawdza warunek, `trigger` wyzwala, `rearm` przywraca do oczekiwania |

**Analiza (`web/dashboard/analysis.py`)**

| Funkcja | Jak działa |
|---|---|
| `quotes_frame` | czyta notowania do `DataFrame`, przelicza walutę i dolicza wskaźniki; pobiera 150 dni więcej niż okres wykresu (`WARMUP_DAYS`), żeby SMA 50 i inne wskaźniki miały wartość od pierwszego dnia |
| `with_indicators` | stopa zwrotu `pct_change()`, SMA `rolling().mean()`, RSI, Bollinger, MACD |
| `rsi` | średnia wzrostów do średniej spadków z 14 świec (wygładzanie Wildera), wzór 100 − 100 / (1 + RS) |
| `macd` | EMA 12 − EMA 26; linia sygnału to EMA 9 z MACD, histogram to różnica obu |
| `max_drawdown` | minimum z `close / close.cummax() − 1` |
| `summarize` | zmiana dzienna, zwrot z okresu (ostatnia / pierwsza cena − 1), zmienność roczna, maks. obsunięcie, maksimum, minimum, średni wolumen, ostatni RSI |
| `normalized`, `returns_correlation` | przeskalowanie cen tak, że pierwszy dzień = 100; korelacja zwrotów liczona tylko na wspólnych dniach, bo kryptowaluty mają notowania w weekendy, a akcje nie |
| `compare_with_benchmark` | zwrot instrumentu i indeksu, beta = kowariancja zwrotów / wariancja zwrotów indeksu, korelacja |
| `in_currency`, `fx_factors` | każda świeca mnożona przez kurs NBP z jej dnia; dzień bez tabeli NBP (weekend, święto) bierze ostatni wcześniejszy kurs |
| `portfolio`, `portfolio_history` | wartość = ilość × ostatnia cena, koszt = ilość × cena zakupu, wynik = wartość − koszt; historia wartości dzień po dniu od pierwszego zakupu |

**Strona (`web/dashboard/`)**

| Funkcja | Jak działa |
|---|---|
| `price_chart` | wykres Plotly: świece albo linia, SMA 20 i 50, opcjonalnie wstęgi Bollingera; zwraca fragment HTML wstawiany do szablonu |
| `instrument_detail` | obsługuje interwał (dzienne / godzinowe), okres, walutę i porównanie z indeksem |
| `run_collector` | uruchamia `python -m collector` jako osobny proces (`subprocess.run`, limit 3 minuty), czyta jego log i zamienia linie na komunikaty. Argumenty przekazywane są listą, bez powłoki, więc tekst z formularza nie może wstrzyknąć polecenia |

---

## 9. Testy

```powershell
python -m django test collector market dashboard --pythonpath web --settings marketanalyzer.settings
```

Projekt ma ok. 130 testów automatycznych, które sprawdzają m.in.:

- przetwarzanie odpowiedzi API – na zapisanych wcześniej odpowiedziach, bez łączenia z internetem,
- zapis do bazy, pomijanie niespójnych notowań i wykrywanie splitu,
- wzory wskaźników (RSI, MACD, wstęgi Bollingera) – porównanie z wartościami liczonymi niezależnie,
- widoki: strony, portfel, alerty, eksport CSV i przeliczanie walut.

Na czas testów Django tworzy osobną, tymczasową bazę `test_marketanalyzer`, więc testy nie zmieniają
prawdziwych danych.

---

## 10. Uruchomienie

Wymagania: Python 3.12 i PostgreSQL z bazą i użytkownikiem `marketanalyzer`.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
# plik .env z danymi dostępowymi do bazy (lista zmiennych w README.md)
python web\manage.py migrate
python web\manage.py runserver
```

Aplikacja działa pod adresem **http://127.0.0.1:8000/**. Instrumenty dodaje się na stronie
„Instrumenty” – po dodaniu automatycznie pobiera się rok historii.

Automatyczne codzienne pobieranie:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\schedule.ps1 install
```

---

## 11. Decyzje projektowe

| Decyzja | Uzasadnienie |
|---|---|
| collector jako osobny program | pobieranie może trwać długo i działa też bez strony (harmonogram o 23:00); błąd albo zawieszenie API nie blokuje serwera WWW |
| Yahoo Finance dla akcji i indeksów | jedno API do akcji z USA i z GPW, notowań godzinowych i wyszukiwarki instrumentów |
| wspólna świeca `Bar` | zmiana formatu jednego API wymaga poprawki tylko w jego providerze; nowe źródło danych to nowa klasa w `collector/providers/` i wpis w `PROVIDERS` |
| PostgreSQL, także w testach | ograniczenia, upsert (`ON CONFLICT`) i typy dziesiętne działają w pełni, a testy sprawdzają tę samą bazę co aplikacja |
| `Decimal` zamiast `float` | `float` ma błędy zaokrągleń (0,1 + 0,2 ≠ 0,3); do obliczeń w Pandas ceny zamieniane są na `float` |
| ograniczenia w bazie i w collectorze | te same warunki poprawności sprawdzane są przed zapisem i przez samą bazę |
| hasło do bazy w `.env` | plik nie trafia do repozytorium, wczytuje go python-dotenv w `settings.py` |
| historia pobrań `FetchRun` | strona pokazuje ostatni przebieg i ostrzega, gdy pobieranie nie działało ponad 26 godzin |
| wyłączony komputer o 23:00 | zadanie uruchamia się przy najbliższej okazji, a collector pobiera od ostatniego zapisanego dnia, więc dane nie giną |
| usunięcie instrumentu | usuwa też jego notowania, alerty i pozycje (`on_delete=CASCADE`); strona wcześniej pokazuje, ile danych zniknie |
| RSI, MACD i wolumen na osobnych wykresach | nigdy dwie osie Y na jednym wykresie; miary o innej skali to osobne wykresy albo wspólna baza 100 |

---

## 12. Ograniczenia

- **Yahoo Finance to nieoficjalne API** – może zmienić format odpowiedzi, wtedy trzeba poprawić `yahoo.py`.
- **Brak historii polskich indeksów w Yahoo** – zamiast WIG20 używany jest fundusz ETF.
- **Dane nie są na żywo** – pobierane są raz dziennie albo na żądanie.
- **Kryptowaluty tylko z Binance** – wolumen dotyczy handlu na tej jednej giełdzie.
- **USDT przeliczane jak USD (1:1)** – NBP nie podaje kursów stablecoinów.
- **Brak logowania** – aplikacja jest przeznaczona do uruchamiania lokalnie przez jedną osobę.

---

## 13. Słowniczek

### Notowania

| Pojęcie | Znaczenie |
|---|---|
| **Świeca (OHLCV)** | notowanie za jeden dzień albo godzinę: **O**pen – cena otwarcia, **H**igh – najwyższa, **L**ow – najniższa, **C**lose – zamknięcia, **V**olume – wolumen. Na wykresie świecowym korpus świecy jest między otwarciem a zamknięciem, a cienkie kreski sięgają do maksimum i minimum |
| **Wolumen** | ile instrumentu kupiono i sprzedano w danym okresie: dla akcji liczba akcji, dla kryptowalut ilość kryptowaluty |
| **Sesja** | godziny działania giełdy; kryptowaluty notowane są całą dobę, 7 dni w tygodniu |
| **Split** | podział akcji, np. 1 akcja na 10 tańszych; cena spada, ale wartość udziałów się nie zmienia |
| **Dywidenda** | część zysku wypłacana akcjonariuszom |
| **Stablecoin (USDT)** | kryptowaluta powiązana z dolarem, 1 USDT ≈ 1 USD |

### Indeksy i fundusze

| Pojęcie | Znaczenie |
|---|---|
| **Indeks** | jedna liczba pokazująca, jak zmieniają się ceny grupy spółek; większe spółki mają większy wpływ. Indeksu nie kupuje się bezpośrednio |
| **S&P 500** | 500 największych spółek z USA |
| **NASDAQ-100** | 100 największych spółek z giełdy Nasdaq, głównie technologicznych |
| **WIG20** | 20 największych spółek z GPW (m.in. PKO BP, Orlen, PZU, KGHM, CD Projekt) |
| **ETF** | fundusz notowany na giełdzie jak akcja, który naśladuje wybrany indeks |
| **TR (Total Return)** | wersja indeksu uwzględniająca dywidendy |
| **Punkt odniesienia (benchmark)** | instrument, z którym porównujemy wyniki, zwykle indeks |

### Symbole

Zapis symboli pochodzi od dostawców danych. Końcówka po kropce oznacza giełdę.

| Zapis | Znaczenie | Przykład |
|---|---|---|
| bez końcówki | akcja z giełdy w USA, w USD | `AAPL` – Apple, `NVDA` – NVIDIA, `MSFT` – Microsoft |
| `.WA` | Giełda Papierów Wartościowych w Warszawie, w PLN | `CDR.WA` – CD Projekt, `PKN.WA` – Orlen (od dawnej nazwy Polski Koncern Naftowy), `PKO.WA` – PKO BP |
| `.DU` | giełda w Düsseldorfie, w EUR | `9PR.DU` – XTB; główne notowanie tej spółki to `XTB.WA` |
| `^` na początku | indeks | `^GSPC` – S&P 500, `^NDX` – NASDAQ-100 |
| kryptowaluta + `USDT` | para na Binance | `BTCUSDT` – bitcoin, `ETHUSDT` – ethereum |

### Wskaźniki i statystyki

| Wskaźnik | Co pokazuje | Jak czytać |
|---|---|---|
| **Stopa zwrotu** | zmiana ceny w procentach | z 100 na 110 = +10% |
| **Zmienność** | jak mocno cena się waha | im wyższa, tym większe ryzyko |
| **Maksymalne obsunięcie** | największy spadek od szczytu | −25% = cena spadła o 1/4 od najwyższego poziomu |
| **SMA 20 / SMA 50** | średnia cena z 20 / 50 ostatnich świec – krótki i dłuższy trend | cena nad średnią = drożej niż średnio; SMA 20 przecina SMA 50 od dołu = często początek wzrostów |
| **EMA** | średnia, w której nowsze dni ważą więcej | reaguje szybciej niż SMA |
| **RSI** | czy cena ostatnio rosła albo spadała zbyt mocno (0–100) | powyżej 70 – wykupienie, poniżej 30 – wyprzedanie |
| **Wstęgi Bollingera** | czy cena jest wysoko czy nisko na tle ostatnich 20 świec | cena przy górnej wstędze – wysoko, przy dolnej – nisko; szerokie wstęgi – duża zmienność |
| **MACD** | czy trend przyspiesza w górę czy w dół | MACD przecina linię sygnału od dołu – sygnał wzrostowy, od góry – spadkowy |
| **Beta** | jak mocno instrument reaguje na ruchy indeksu | 1,5 – przy wzroście indeksu o 1% instrument zwykle rośnie o 1,5% |
| **Korelacja** | czy dwa instrumenty zmieniają się razem | od −1 (przeciwnie) przez 0 (bez związku) do 1 (razem) |

Wskaźniki techniczne opisują to, co działo się z ceną w przeszłości. Nie są prognozą.
