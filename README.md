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
│   ├── market/           # modele: Instrument, Quote, IntradayQuote, Alert, Position (wspólne z collectorem)
│   └── dashboard/        # aplikacja: analiza i wizualizacja
├── requirements.txt      # zależności i skrócona instrukcja uruchomienia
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
- [x] notowania godzinowe (`IntradayQuote`, świece 1h) obok dziennych, z przełącznikiem interwału na stronie instrumentu
- [x] alerty cenowe sprawdzane przez collector po każdym pobraniu notowań
- [x] portfel inwestycyjny: zakupy, bieżąca wartość i wynik, historia wartości osobno dla każdej waluty
- [x] przeliczanie walut: wybór waluty wyświetlania (PLN, USD, EUR) według średnich kursów NBP

## Dashboard

| Strona | Zawartość |
|---|---|
| `/` przegląd | instrumenty na przeglądzie (× usuwa z widoku albo całkowicie, „Dodaj do widoku” przywraca), tabela statystyk, porównanie wyników (start okresu = 100), korelacja dziennych stóp zwrotu, przycisk pobrania najnowszych danych |
| `/instrument/<id>/` | statystyki instrumentu z RSI, wykres świecowy albo liniowy ze średnimi SMA 20/50 i wstęgami Bollingera, porównanie z indeksem, wykresy RSI i MACD, wolumen, pobranie danych tego instrumentu; świece dzienne albo godzinowe |
| `/instruments/` | dodawanie instrumentów z podpowiedziami (z automatycznym pobraniem roku historii), zmiana krótkiej nazwy, ukrywanie i usuwanie |
| `/portfolio/` | portfel: dodawanie zakupów, dla każdej waluty (albo w wybranej walucie wyświetlania) podsumowanie (koszt, wartość, wynik), pozycje z udziałem, wykres i eksport CSV wartości w czasie |
| `/alerts/` | alerty cenowe: dodawanie, lista z bieżącą wartością warunku, ponowne uzbrajanie i usuwanie |

- Okres analizy (30, 90, 180, 365 dni) wybiera się przyciskami nad wykresami (parametr `?days=`).
- Na stronie instrumentu przełącznik **Dzienne / Godzinowe** (parametr `?interval=1h`) zmienia świece na godzinowe
  z okresami 7, 14, 30 i 60 dni. Wskaźniki (SMA, RSI, wstęgi Bollingera, MACD) liczone są wtedy na świecach
  godzinowych, np. RSI 14 obejmuje 14 godzin. Oś czasu pomija noce, weekendy i dni bez sesji, a godziny
  wyświetlane są w czasie polskim. Przegląd (`/`) pozostaje na notowaniach dziennych.
- Każdy aktywny instrument ma zapamiętany styl serii: kolor z 8-kolorowej palety wykresów, a od dziewiątego
  instrumentu te same kolory z linią kreskowaną, potem kropkowaną. Style pozostałych nie zmieniają się przy dodawaniu
  i ukrywaniu, a ukrycie albo usunięcie instrumentu zwalnia jego styl dla następnego dodanego.
- Instrumenty usunięte z widoku przeglądu zapamiętuje sesja przeglądarki; nowo dodany instrument jest widoczny od razu.
- Instrument ma krótką nazwę (np. „Apple”, „CD Projekt Red”, „PKO”) używaną na wykresach i listach; tabele pokazują
  obok symbol, a pod spodem pełną nazwę. Krótka nazwa to pełna nazwa bez formy prawnej (S.A., Inc., Corporation),
  a gdy jest dłuższa niż 20 znaków albo jest kodem GPW (np. „WIG20 D.WIND PLN”) - ticker bez końcówki giełdy.
  Dla pary Binance to nazwa kryptowaluty z podpowiedzi albo waluta bazowa. Zmienisz ją na stronie „Instrumenty”.
- Formularz dodawania podpowiada instrumenty wybranego typu po nazwie albo symbolu (np. „orlen”, „bitcoin”):
  akcje - spółki i ETF, indeksy - indeksy i ETF, kryptowaluty - istniejące pary Binance z USDT. Z kilku notowań
  tej samej spółki na różnych giełdach podpowiadane jest tylko główne (np. XTB.WA). Wyszukuje collector
  (`python -m collector search <tekst> --type <typ>`), uruchamiany przez stronę jak przy pobieraniu.
- Komunikaty pojawiają się w prawym dolnym rogu nad stroną; potwierdzenia znikają same, błędy do zamknięcia.
  Pobranie wielu instrumentów kończy się jednym podsumowaniem, a osobno pokazywane są tylko ostrzeżenia,
  błędy i wyzwolone alerty.
- Wykresy są po polsku (nazwy miesięcy, przecinek dziesiętny, podpowiedzi paska narzędzi) dzięki
  słownikowi `web/dashboard/static/dashboard/plotly-locale-pl.js`. Przy akcjach oś czasu pomija weekendy.
- Przyciski pobierania i dodawania uruchamiają collector jako osobny proces (`python -m collector ...`),
  więc collector pozostaje samodzielnym programem - strona WWW wywołuje go tak jak harmonogram zadań.
- Eksport do CSV: na stronie instrumentu notowania z wybranego okresu i interwału (OHLCV, stopa zwrotu
  i wskaźniki; dla świec godzinowych kolumna `czas` z godziną polską i `czas_utc`, jednoznaczna przy zmianie czasu), na przeglądzie tabela statystyk wybranych instrumentów. Dwa warianty pliku:
  **Excel** (średnik, przecinek dziesiętny, UTF-8 z BOM - otwiera się dwuklikiem w polskim Excelu)
  i **standardowy** (przecinek, kropka dziesiętna - do Pandas, R itp.).
- Alerty: warunek „cena co najmniej / co najwyżej” (ostatnie zamknięcie - najnowsza świeca godzinowa, a bez niej
  dzienna) albo „wzrost / spadek dzienny o co najmniej X%” (dwa ostatnie zamknięcia dzienne). Alert wyzwala się
  jednorazowo; liczba wyzwolonych alertów widnieje w nawigacji obok „Alerty”. Strona instrumentu ma przycisk
  „Dodaj alert” z wybranym już instrumentem.
- Portfel: zakup to instrument, ilość, cena za sztukę w walucie notowań i data. Zakupy jednego instrumentu
  sumują się w pozycję ze średnią ceną zakupu. W walutach notowań USD, PLN i USDT mają osobne podsumowania
  i wykresy, a po wyborze waluty wyświetlania portfel ma jedno podsumowanie (patrz niżej). Bieżąca wartość liczona jest z ostatniego zamknięcia (najnowsza świeca
  godzinowa, a bez niej dzienna), a historia wartości z zamknięć dziennych - w dniu bez sesji obowiązuje ostatnie
  zamknięcie, a przed pierwszym notowaniem instrumentu pozycja wyceniana jest po cenie zakupu.
- Waluta wyświetlania: lista „Waluta” w nagłówku (waluty notowań, PLN, USD, EUR), zapamiętana w sesji.
  Po wyborze waluty ceny są przeliczane średnim kursem NBP (tabela A) z dnia notowania, a w dzień bez tabeli
  z ostatniego wcześniejszego kursu; stopy zwrotu, zmienność, wskaźniki i wykresy liczone są na przeliczonych
  cenach, więc obejmują też zmianę kursu waluty. Stablecoiny (USDT, USDC, FDUSD) przeliczane są jak USD (1:1).
  W portfelu koszt zakupu przeliczany jest po kursie z dnia zakupu, a wartość po kursie z dnia wyceny.
  Instrument w walucie bez kursu NBP zostaje w walucie notowań. Alerty i lista zakupów są zawsze w walucie
  notowań, a eksport CSV - w walucie wyświetlania (z jej kodem w nazwie pliku).
- Aplikacja nie ma logowania - przeznaczona jest do uruchamiania lokalnie.

Statystyki (`web/dashboard/analysis.py`):
- **zmiana 1D i w okresie** - względem poprzedniego i pierwszego zamknięcia w okresie,
- **zmienność roczna** - odchylenie standardowe dziennych stóp zwrotu × √252 dla akcji, × √365 dla kryptowalut;
  dla świec godzinowych mnożnik to √(mediana świec na dzień × 252 albo 365),
- **maksymalne obsunięcie** - największy spadek ceny od wcześniejszego szczytu w okresie,
- **RSI 14** - wskaźnik siły względnej metodą Wildera (wygładzanie wykładnicze z wagą 1/14);
  od 70 strefa wykupienia, do 30 wyprzedania; bez żadnych zmian ceny w okresie wskaźnika RSI wynosi 50,
- **wstęgi Bollingera (20, 2σ)** - SMA 20 plus/minus dwa odchylenia standardowe (populacji) z 20 dni;
  wskaźniki liczone są z 150-dniowym zapasem historii przed okresem (dla świec godzinowych 150 świec),
  żeby zgadzały się z wartościami liczonymi na pełnej historii,
- **MACD (12, 26, 9)** - różnica średnich wykładniczych z 12 i 26 dni, linia sygnału (EMA 9 z MACD) i histogram,
- **porównanie z punktem odniesienia** - zwrot instrumentu i indeksu, różnica w punktach procentowych,
  beta (kowariancja dziennych zwrotów / wariancja zwrotów indeksu) i korelacja, liczone na wspólnych dniach.
  Domyślny punkt odniesienia: dla akcji indeks w tej samej walucie, dla kryptowalut BTC; można wybrać dowolny
  aktywny instrument albo wyłączyć porównanie,
- **korelacja** - liczona tylko na dniach, w których notowane są wszystkie instrumenty
  (kryptowaluty mają też weekendy).

## Collector

Pobiera notowania OHLCV dzienne (`market_quote`) i godzinowe (`market_intradayquote`, początek świecy w UTC)
i zapisuje je w tabelach aplikacji `market` (przez Django ORM).

| Typ instrumentu | Źródło | Przykładowe symbole |
|---|---|---|
| `crypto` | Binance, publiczne API | `BTCUSDT`, `ETHUSDT` |
| `stock`  | Yahoo Finance, endpoint wykresów (nieoficjalny) | `AAPL`, `MSFT`, `CDR.WA`, `PKO.WA` |
| `index`  | Yahoo Finance, jak akcje | `^GSPC` (S&P 500), `^NDX` (NASDAQ-100), `ETFBW20TR.WA` |

Po notowaniach `fetch` pobiera też średnie kursy NBP (`market_exchangerate`, API `api.nbp.pl`, tabela A)
walut notowań aktywnych instrumentów oraz walut wyświetlania: za pierwszym razem dwa lata wstecz, potem od
ostatniego zapisanego dnia. Błąd kursu trafia do logu i kodu wyjścia, ale nie zmienia wyniku przebiegu.

Yahoo nie udostępnia historii polskich indeksów (WIG20, WIG - tylko bieżący dzień), dlatego jako punkt
odniesienia dla GPW służy fundusz Beta ETF WIG20TR (`ETFBW20TR.WA`), który odwzorowuje WIG20 z dywidendami:

```powershell
python -m collector add ^GSPC --type index
python -m collector add ETFBW20TR.WA --type index --name "WIG20TR (Beta ETF WIG20TR)"
```

```powershell
python -m collector add BTCUSDT --type crypto     # nazwa, waluta i giełda pobierane z API
python -m collector add CDR.WA --type stock
python -m collector fetch                         # wszystkie aktywne instrumenty, świece dzienne i godzinowe
python -m collector fetch --symbol AAPL --days 30 # wybrane symbole, ostatnie 30 dni
python -m collector fetch --interval 1h           # tylko świece godzinowe (1d - tylko dzienne)
python -m collector list                          # instrumenty i liczba notowań
python -m collector search orlen --type stock     # podpowiedzi instrumentów (JSON), bez bazy danych
```

- Pierwsze pobranie obejmuje rok wstecz, kolejne zaczynają od ostatniego zapisanego dnia.
  Ten dzień jest pobierany ponownie, bo mógł zostać zapisany w trakcie sesji.
- Jeśli ponownie pobrany dzień (albo świeca) ma cenę różną od zapisanej o ponad połowę, dostawca przeliczył
  historię (np. po splicie akcji) - collector pobiera wtedy od nowa całą zapisaną historię instrumentu.
- Odpowiedź dostawcy w nieoczekiwanym formacie (np. strona HTML zamiast JSON) jest błędem tego instrumentu
  i nie przerywa pobierania pozostałych.
- Świece godzinowe: pierwsze pobranie obejmuje 60 dni, kolejne zaczynają od ostatniej zapisanej świecy.
  Yahoo udostępnia świece godzinowe najwyżej z 730 ostatnich dni. Akcje z USA mają świece od 9:30 czasu
  nowojorskiego (ostatnia sesji trwa pół godziny). Punkt z bieżącą ceną, który Yahoo dokleja na końcu
  odpowiedzi poza siatką pełnych świec, jest pomijany.
- Błąd świec godzinowych instrumentu oznacza go w historii pobrań jako nieudany, nawet jeśli notowania
  dzienne zapisały się poprawnie.
- Po zapisaniu notowań `fetch` sprawdza oczekujące alerty pobranych instrumentów. Wyzwolony alert trafia do logu
  jako ostrzeżenie (np. `Alert Apple (AAPL): cena co najmniej 250 USD (obecnie 251,3 USD)`), więc po pobraniu przyciskiem
  widać go od razu na stronie.
- Notowanie z istniejącym dniem jest nadpisywane, a notowanie niespójne (np. zamknięcie powyżej
  maksimum) pomijane z ostrzeżeniem.
- Błąd jednego instrumentu nie przerywa pozostałych. Kod wyjścia 1 oznacza, że coś się nie udało.
- `--log-file <ścieżka>` (przed nazwą polecenia) dopisuje log także do pliku.

### Automatyczne pobieranie (Harmonogram zadań Windows)

Skrypt `scripts/schedule.ps1` tworzy zadanie `\MarketAnalyzer\Collector`, które codziennie uruchamia
`python -m collector fetch` bez okna konsoli i zapisuje log w `logs\collector.log`.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\schedule.ps1 install            # codziennie o 23:00
powershell -ExecutionPolicy Bypass -File scripts\schedule.ps1 install -Time 21:30 # inna godzina
powershell -ExecutionPolicy Bypass -File scripts\schedule.ps1 status             # stan, wynik, koniec logu
powershell -ExecutionPolicy Bypass -File scripts\schedule.ps1 run                # uruchom teraz
powershell -ExecutionPolicy Bypass -File scripts\schedule.ps1 uninstall          # usuń zadanie
```

- Domyślna godzina 23:00 wypada po zamknięciu GPW (17:05) i giełd w USA (22:00 czasu polskiego).
- Zadanie działa na koncie bieżącego użytkownika, gdy jest zalogowany - nie wymaga hasła ani
  uprawnień administratora. Jeśli komputer był wyłączony o tej godzinie, zadanie uruchomi się
  przy najbliższej okazji.
- Zadanie widać też w graficznym Harmonogramie zadań (`taskschd.msc`), w folderze `MarketAnalyzer`.

### Historia pobrań

Każde `fetch` zapisuje przebieg w tabeli `market_fetchrun`: źródło (`--trigger schedule|web|cli`),
wynik (sukces, częściowy, błąd), liczbę instrumentów i notowań oraz treść błędów.
- Przegląd i strona „Instrumenty” pokazują ostatnie pobranie, a „Instrumenty” także 10 ostatnich przebiegów
  i czas ostatniego pobrania każdego instrumentu.
- Gdy harmonogram nie pobierał danych od ponad 26 godzin, strona wyświetla ostrzeżenie - chyba że zadanie
  w Harmonogramie zadań jest wyłączone (stan sprawdzany przez `Get-ScheduledTask`, najwyżej raz na minutę).
- Przebieg bez zakończenia starszy niż 30 minut jest oznaczany jako przerwany.

## Uruchomienie środowiska developerskiego (Windows)

```powershell
# 1. środowisko wirtualne i zależności
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt

# 2. konfiguracja lokalna: plik .env w katalogu głównym (nie trafia do repozytorium)
#    DJANGO_SECRET_KEY=<wygenerowany klucz, polecenie niżej>
#    DJANGO_DEBUG=True
#    DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost
#    POSTGRES_PASSWORD=<hasło roli marketanalyzer>
#    opcjonalnie POSTGRES_DB, POSTGRES_USER, POSTGRES_HOST, POSTGRES_PORT
#    (domyślnie marketanalyzer, marketanalyzer, localhost, 5432)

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
