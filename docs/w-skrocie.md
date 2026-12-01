# MarketAnalyzer w skrócie

Krótki podgląd do prezentacji. Pełny opis: [dokumentacja.md](dokumentacja.md).

**W jednym zdaniu:** aplikacja pobiera ceny akcji, indeksów i kryptowalut z API, zapisuje je
w PostgreSQL i pokazuje w Django jako wykresy, statystyki, portfel i alerty.

---

## Jak to działa

```mermaid
flowchart LR
    A["API<br/>Binance, Yahoo, NBP"] --> B["collector<br/>(Python)"]
    B --> C[("PostgreSQL")]
    C --> D["Django<br/>Pandas + Plotly"]
    D --> E["przeglądarka"]
    H["Harmonogram<br/>codziennie 23:00"] -.-> B
    D -.->|"przycisk „Pobierz”"| B
```

| Część | Co robi |
|---|---|
| **collector** | pobiera ceny z API i zapisuje je do bazy |
| **PostgreSQL** | przechowuje notowania, kursy walut, portfel i alerty |
| **Django** | czyta dane z bazy, liczy (Pandas) i rysuje wykresy (Plotly) |

Collector i strona to **dwa osobne programy** – łączy je tylko baza.

---

## Skąd dane

| Dane | Źródło | Przykład |
|---|---|---|
| kryptowaluty | **Binance** | `BTCUSDT` |
| akcje i indeksy | **Yahoo Finance** | `AAPL`, `CDR.WA`, `^GSPC` |
| kursy walut | **NBP** | `USD`, `EUR` |

Wszystkie darmowe, bez klucza API.

---

## Pobieranie w 5 krokach

1. Zapytanie HTTP do API (`requests`).
2. Odpowiedź w JSON-ie.
3. Osobny „provider” dla każdego API zamienia ją na wspólną **świecę OHLCV**.
4. Sprawdzenie danych – błędne świece są odrzucane.
5. Zapis do bazy – istniejący dzień jest nadpisywany, nie dublowany.

Pierwszy raz: **rok wstecz**. Potem: **od ostatniego zapisanego dnia**.
Uruchamia: **harmonogram (23:00)**, **przycisk na stronie** albo `python -m collector fetch`.

---

## Co jest w aplikacji

| Strona | Co pokazuje |
|---|---|
| **Przegląd** | statystyki, porównanie wyników, korelacja |
| **Instrument** (kliknij nazwę) | świece dzienne / godzinowe, SMA, Bollinger, RSI, MACD, wolumen, porównanie z indeksem |
| **Instrumenty** | dodawanie spółek i krypto z podpowiedziami |
| **Portfel** | zakupy, wartość, zysk / strata |
| **Alerty** | powiadomienie, gdy cena przekroczy próg |

Plus: **wybór waluty** (PLN / USD / EUR po kursach NBP) i **eksport CSV**.

---

## Który plik co robi

| Plik | Co robi |
|---|---|
| `collector/providers/` | rozmowa z API |
| `collector/service.py` | sprawdzanie i zapis do bazy |
| `web/market/models.py` | tabele w bazie |
| `web/dashboard/analysis.py` | obliczenia (Pandas) |
| `web/dashboard/charts.py` | wykresy (Plotly) |
| `web/dashboard/views.py` | strony WWW |

---

## Pojęcia

| Pojęcie | Znaczenie |
|---|---|
| **OHLCV** | Open, High, Low, Close, Volume – otwarcie, maksimum, minimum, zamknięcie, wolumen |
| **Wolumen** | ile akcji / krypto kupiono i sprzedano |
| **Indeks** | jedna liczba dla grupy spółek; większe spółki ważą więcej |
| **ETF** | fundusz kupowany jak akcja, naśladuje indeks |

## Symbole

| Zapis | Znaczenie | Przykład |
|---|---|---|
| bez końcówki | akcja z USA | `AAPL` = Apple |
| `.WA` | giełda w Warszawie | `CDR.WA` = CD Projekt, `PKN.WA` = Orlen |
| `.DU` | giełda w Düsseldorfie | `9PR.DU` = XTB |
| `^` | indeks | `^GSPC` = S&P 500 |
| `...USDT` | krypto na Binance | `BTCUSDT` = bitcoin |

Zamiast WIG20 (brak historii w Yahoo) → fundusz **Beta ETF WIG20TR** (`ETFBW20TR.WA`).

## Wskaźniki

| Wskaźnik | Pytanie | Jak czytać |
|---|---|---|
| **SMA 20 / 50** | jaki trend? | średnia z 20 / 50 dni; 20 przecina 50 od dołu = wzrosty |
| **RSI** | za mocno rosło / spadało? | > 70 „za drogo”, < 30 „za tanio” |
| **Bollinger** | wysoko czy nisko? | górna wstęga = wysoko, dolna = nisko |
| **MACD** | trend przyspiesza? | przecięcie sygnału od dołu = w górę, od góry = w dół |
| **Beta** | jak reaguje na rynek? | 1,5 = indeks +1%, spółka +1,5% |
| **Korelacja** | chodzą razem? | −1 przeciwnie … 1 razem |

---

## Uruchomienie

```powershell
.venv\Scripts\activate
python web\manage.py runserver
```

→ **http://127.0.0.1:8000/**

**Co to `.venv\Scripts\activate`?** Włącza **środowisko wirtualne** – osobnego Pythona tylko dla
tego projektu, z bibliotekami z `requirements.txt` (Django, Pandas, Plotly…). Po aktywacji w terminalu
widać `(.venv)`. Bez niej `python` nie znajdzie Django. Działa tylko w danym oknie terminala,
wyłącza się poleceniem `deactivate`. Nie ma związku z pobieraniem danych – `Scripts` to po prostu
folder w `.venv`, w którym leżą `python.exe` i `pip.exe`.

| Polecenie | Co robi |
|---|---|
| `.venv\Scripts\activate` | włącza środowisko projektu |
| `python web\manage.py runserver` | uruchamia stronę WWW |
| `python -m collector fetch` | ręcznie pobiera najnowsze dane |
| `powershell -ExecutionPolicy Bypass -File scripts\schedule.ps1 install` | ustawia codzienne pobieranie w Harmonogramie Windows |
