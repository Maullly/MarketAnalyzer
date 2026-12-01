# MarketAnalyzer – dokumentacja projektu

**Temat:** Pobieranie, przechowywanie i analiza danych rynków finansowych z wykorzystaniem języka Python
**Repozytorium:** github.com/Maullly/MarketAnalyzer
**Krótka wersja do prezentacji:** [w-skrocie.md](w-skrocie.md)

## Spis treści

1. [Cel i zakres projektu](#1-cel-i-zakres-projektu)
2. [Architektura](#2-architektura)
3. [Źródła danych](#3-źródła-danych)
4. [Pobieranie danych – collector](#4-pobieranie-danych--collector)
5. [Baza danych](#5-baza-danych)
6. [Analiza danych](#6-analiza-danych)
7. [Aplikacja WWW](#7-aplikacja-www)
8. [Struktura kodu](#8-struktura-kodu)
9. [Testy](#9-testy)
10. [Uruchomienie](#10-uruchomienie)
11. [Ograniczenia](#11-ograniczenia)
12. [Słowniczek](#12-słowniczek)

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
minimum, zamknięcia i wolumen. Opis pojęć i zapisu symboli jest w [słowniczku](#12-słowniczek).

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

- **okres analizy** – 30, 90, 180 albo 365 dni (dla świec godzinowych 7–60 dni),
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

## 11. Ograniczenia

- **Yahoo Finance to nieoficjalne API** – może zmienić format odpowiedzi, wtedy trzeba poprawić `yahoo.py`.
- **Brak historii polskich indeksów w Yahoo** – zamiast WIG20 używany jest fundusz ETF.
- **Dane nie są na żywo** – pobierane są raz dziennie albo na żądanie.
- **Kryptowaluty tylko z Binance** – wolumen dotyczy handlu na tej jednej giełdzie.
- **USDT przeliczane jak USD (1:1)** – NBP nie podaje kursów stablecoinów.
- **Brak logowania** – aplikacja jest przeznaczona do uruchamiania lokalnie przez jedną osobę.

---

## 12. Słowniczek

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
