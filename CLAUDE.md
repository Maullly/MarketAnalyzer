# MarketAnalyzer - konwencje

Opis projektu, architektura i uruchomienie: `README.md`. Tu tylko zasady pisania kodu
(wzorowane na d3k-acceptance-tests).

## Język
- Identyfikatory (moduły, klasy, funkcje, zmienne) po angielsku.
- Komentarze, docstringi, komunikaty błędów i teksty dla użytkownika po polsku.
- Komunikaty commitów po angielsku.

## Komentarze
- Docstring opisuje KONTRAKT: co funkcja/klasa robi, co gwarantuje wołającemu, co rzuca.
  Bez „dlaczego” i bez streszczania implementacji. Zwykle 1-3 linie.
- Komentarz `#` służy wyłącznie uzasadnieniu decyzji, której nie widać w kodzie.
  Najwyżej 2 linie, a ze wskaźnikiem do dokumentacji (`patrz README.md`, `docs/...`) najwyżej 4.
  Dłuższe uzasadnienie idzie do dokumentacji, a w kodzie zostaje wskaźnik.
- Komentarze piszemy prozą, bez wklejania fragmentów kodu. Nie komentujemy tego, co mówi sam kod.
- `TODO` tylko z konkretem, co ma powstać.

## Commity - Conventional Commits 1.0.0
- Temat: `<type>(<scope>): <opis>`, opis po angielsku w trybie rozkazującym, mała litera,
  bez kropki, cała linia do ok. 72 znaków.
- Typy: `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `build`, `ci`, `perf`, `style`.
- Scope = część projektu: `web`, `market`, `dashboard`, `collector`, `db`; zmianę przekrojową zostaw bez scope.
- Autorem commitów jest wyłącznie właściciel repozytorium: bez linii `Co-Authored-By` (także Claude)
  i bez dopisków o wygenerowaniu przez AI w commitach i opisach pull requestów.

## Testy
- Wszystkie testy z katalogu głównego:
  `python -m django test collector market dashboard --pythonpath web --settings marketanalyzer.settings`
- Testy klientów API (`collector/providers`) działają na zapisanych odpowiedziach, bez sieci.

## Podział aplikacji Django
- `market` - jedyne miejsce na modele danych rynkowych; zapisuje do nich collector, czyta dashboard.
- `dashboard` - widoki, analiza i wykresy; bez własnych modeli. Obliczenia w `analysis.py` (Pandas),
  wykresy w `charts.py` (Plotly), widoki tylko łączą jedno z drugim.

## Wykresy
- Kolory serii ze stałej palety `SERIES_COLORS` w `charts.py`, w kolejności - nie dodawaj nowych odcieni.
  Kolor należy do instrumentu (kolejność dodania), nie do pozycji na liście.
- Nigdy dwie osie Y na jednym wykresie; dwie miary o różnej skali to dwa wykresy albo wspólna baza (= 100).
- Każda wartość z wykresu musi być też dostępna poza dymkiem (tabela, etykieta).
- `collector/providers` nie importuje Django - logika zapisu do bazy jest w `collector/service.py`.
- `web` nie importuje pakietu `collector`; uruchamia go jako proces przez `dashboard/collector_runner.py`.
  Wyjście collectora (format logu) jest kontraktem - zmiana formatu wymaga zmiany `LOG_LINE` w runnerze.
- Harmonogram zadań: `scripts/schedule.ps1`. Plik zapisany jako UTF-8 z BOM, bo Windows PowerShell 5.1
  czyta pliki bez BOM w kodowaniu systemowym i psuje polskie znaki.

## Baza danych
- Lokalny PostgreSQL (localhost:5432, baza i rola `marketanalyzer`), dane dostępowe tylko w `.env`.
- SQLite nie jest używany - także w testach (Django tworzy tymczasową bazę `test_marketanalyzer`).
