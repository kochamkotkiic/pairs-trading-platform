# Kwestie otwarte

Decyzje, których zespół jeszcze nie podjął. Nie rozstrzygamy ich w kodzie „po cichu”: najpierw ustalenie (zespół, w razie potrzeby prowadzący), potem zmiana kontraktu (`docs/contract.md`) i kodu.

| ID | Pytanie | Status | Od | Właściciel |
|---|---|---|---|---|
| OQ-1 | W czym przechowywać wyniki symulacji? | rozstrzygnięte 04.12.2026 | 27.11.2026 | O3 |
| OQ-2 | Jak ma wyglądać dashboard? | rozstrzygnięte 20.12.2026 | 27.11.2026 | O3 (+O1, O2) |
| OQ-3 | Jaka będzie finalna infrastruktura platformy? | rozstrzygnięte 04.12.2026 | 27.11.2026 | O3 |

## OQ-1: Przechowywanie wyników symulacji

> **Rozstrzygnięcie (04.12.2026):** SQLite w trybie WAL przez SQLAlchemy, jeden plik na osobę (w kontenerze `/app/results/ptp.sqlite`, wolumen Dockera `results`), poza gitem. Dostęp tylko przez `ptp.db.repository`. Z bazy korzystają tylko programy w kontenerach. Uzasadnienie i ograniczenia: `docs/ARCHITECTURE.md` §5.

**Co trzeba przechowywać** (niezależnie od technologii, zakres w `docs/contract.md` §13): przebiegi symulacji z konfiguracją i statusem, dziennik transakcji, krzywą kapitału, metryki, wybrane pary, opcjonalnie sygnały.

**Możliwe kierunki (do oceny, bez rozstrzygnięcia):**

- relacyjna baza danych działająca jako osobna usługa,
- baza plikowa, działająca w procesie aplikacji,
- zwykłe pliki na dysku (np. osobny folder na każdy przebieg).

**Od tej decyzji zależą:** moduł `ptp.db`, endpointy API zwracające wyniki (`docs/contract.md` §12), `docker-compose.yml`, konfiguracja CI.

## OQ-2: Wygląd dashboardu

**Kontekst.** Wiemy, co dashboard ma umożliwiać (funkcje od prowadzącego): wybór instrumentów, strategii i modelu ML, ustawienie parametrów handlu i ryzyka, uruchomienie symulacji, przegląd wyników, wykresów i historii transakcji oraz porównanie wariantu bez ML i z ML. Nie ustaliliśmy jeszcze, jak ma to wyglądać.

**Do ustalenia:**

- podział na strony lub zakładki i przepływ użytkownika (od konfiguracji do wyników),
- jakie wykresy i tabele pokazujemy na każdej stronie (np. spread i Z-score pary, krzywa kapitału, porównanie przebiegów, ważność cech ML),
- kto przygotowuje które wykresy (szkielet O3, wykresy domenowe O1 i O2).

**Od tej decyzji zależą:** endpointy API potrzebne interfejsowi (`docs/contract.md` §12), zakres prac O3 w F1 i F3, wkład O1 i O2 w interfejs.

**Proponowany krok:** szkic ekranów (np. makieta) do omówienia w zespole, a potem z prowadzącym.

**Decyzja (20.12.2026).** Pięć stron w Streamlit (`frontend/`), według makiety v2 na prawdziwych przebiegach:

1. **New backtest:** wybór sektora i parametrów strategii (lookback, progi Z-score), koszty. Stała metoda badania: okres rozwojowy 2010–2022, formowanie 5 lat, handel i krok 6 miesięcy, ustawienia wyboru par zespołu (podgląd tylko do odczytu). Hold-out 2023–2026 widoczny, ale zablokowany. Filtr ML od fazy F2.
2. **Runs:** lista przebiegów ze statusem i metrykami; otwieranie, porównywanie, usuwanie.
3. **Run results:** metryki, krzywa kapitału ze spadkami, powody zamknięcia, wynik każdego okna, historia transakcji.
4. **Pair explorer:** pary w oknie, Z-score spreadu z transakcjami, ceny obu spółek, stabilność par między oknami.
5. **Compare runs:** krzywe kapitału i metryki kilku przebiegów; miejsca na porównanie z ML, przedział ufności Sharpe'a i ważność cech (wymagają uzgodnień w kontrakcie).

Dashboard rozmawia wyłącznie z API; do tego dodano `/universes` i `/prices` (`docs/contract.md` §12).

## OQ-3: Finalna infrastruktura

> **Rozstrzygnięcie (04.12.2026):** każdy uruchamia platformę lokalnie (`docker compose up --build`, potrzebny Docker Desktop), bez wspólnego serwera. Dwie usługi: `api` (FastAPI, port 8000) i `frontend` (Streamlit, port 8501), bez kontenera bazy danych. CI: ruff + pytest (bez dodatkowych usług) oraz sprawdzenie poprawności `docker-compose.yml`. Szczegóły: `docs/ARCHITECTURE.md`.

**Kontekst.** Na razie zakładamy uruchamianie lokalne jednym poleceniem (Docker Compose), bez docelowego serwera. 

**Do ustalenia:**

- z jakich usług składa się platforma (API, interfejs, ewentualne przechowywanie wyników),
- co uruchamiamy w CI (np. czy testy potrzebują dodatkowych usług).

**Od tej decyzji zależą:** `docker-compose.yml`, pliki Dockerfile, konfiguracja CI, instrukcja uruchomienia w `README.md`.

**Zależy od:** OQ-1 (przechowywanie wyników).
