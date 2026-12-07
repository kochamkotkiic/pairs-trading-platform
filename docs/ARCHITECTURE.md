# Architektura systemu

Dokument opisuje, z czego składa się platforma, jak ją uruchomić i jak jej części ze sobą rozmawiają. Interfejsy i formaty danych są opisane w kontrakcie (`docs/contract.md`). Ustalenia z tego dokumentu zamykają kwestie otwarte OQ-1 i OQ-3 (`docs/open-questions.md`).

## 1. Uruchamianie

- Każdy uruchamia platformę **u siebie, na `localhost`**, jedną komendą: `docker compose up --build`.
- Na każdym komputerze potrzebny jest **Docker Desktop**.
- **Nie ma wspólnego serwera.** Każdy ma własną, niezależną instancję z własnymi wynikami.

| Adres | Co tam jest |
|---|---|
| http://localhost:8501 | dashboard (Streamlit) |
| http://localhost:8000/docs | API z dokumentacją na żywo (FastAPI) |

Porty można zmienić w `.env` (`PTP_API_PORT`, `PTP_FRONTEND_PORT`, wzór w `.env.example`).

## 2. Usługi (kontenery)

| Usługa | Technologia | Port | Co robi |
|---|---|---|---|
| `api` | FastAPI + Uvicorn | 8000 | Przyjmuje żądania, uruchamia backtester i moduły O1/O2, zapisuje i udostępnia wyniki. |
| `frontend` | Streamlit | 8501 | Dashboard. Rozmawia **wyłącznie** z API. |

**Nie ma kontenera bazy danych.** Wyniki trzyma SQLite, czyli plik obsługiwany w procesie API (§5).

Pliki: `docker-compose.yml`, `docker/api.Dockerfile`, `docker/frontend.Dockerfile`.

## 3. Komunikacja między modułami

```
           HTTP/JSON                 wywołanie w Pythonie           interfejsy + rejestr wtyczek
Dashboard ───────────► API (FastAPI) ─────────────────► Backtester ────────────────────────► moduły O1/O2
(Streamlit)            │   BacktestConfig                    │       (Strategy, PairSelector,
                       │                                     │        SignalFilter, ...)
                       ▼                                     ▼
              ptp.db.repository ◄──── BacktestResult ────────┘
                       │                                         dane: Parquet (data/)
                       ▼                                         modele: models/
              SQLite (WAL), wolumen results
```

| Połączenie | Sposób |
|---|---|
| Dashboard ↔ API | HTTP/JSON. Dashboard nie sięga bezpośrednio do bazy ani do kodu O1/O2, więc można go wymienić bez zmian w reszcie systemu. |
| API → backtester | Zwykłe wywołanie w Pythonie: `Backtester.run(config: BacktestConfig, progress)`. |
| Backtester ↔ moduły O1/O2 | Interfejsy (`Strategy`, `PairSelector`, `SignalFilter`, …) i rejestr wtyczek (`ptp.core.registry`). Dane przechodzą jako tabele (DataFrame) o stałych kolumnach z kontraktu. |
| Wyniki → baza | Tylko przez `ptp.db.repository.Repository` (O3). Moduły O1/O2 nie zapisują niczego do bazy. |

### 3.1 Długie symulacje i kolejka

1. Dashboard wysyła `POST /backtests` z `BacktestConfig`.
2. API sprawdza konfigurację (schemat oraz to, czy wskazane wtyczki istnieją; błąd daje 422), zapisuje przebieg ze statusem `pending` i **od razu** zwraca `run_id` (HTTP 202).
3. Przebieg trafia do kolejki. **Naraz działa jedna symulacja**, kolejne czekają w kolejności zgłoszenia (FIFO).
4. W trakcie symulacji status zmienia się na `running`, a `progress` rośnie od 0 do 1.
5. Dashboard co kilka sekund pyta `GET /backtests/{run_id}`, aż status będzie `done` albo `failed` (wtedy pole `error` zawiera opis błędu).

Kolejkę realizuje jeden wątek roboczy w procesie API (`ThreadPoolExecutor(max_workers=1)`). Wynikają z tego dwie zasady:

- API działa jako **jeden proces** (bez `uvicorn --workers N`), bo kolejka żyje w pamięci tego procesu.
- Po restarcie API przebiegi, które były `pending` lub `running`, dostają status `failed` z opisem „interrupted”. Trzeba je uruchomić ponownie.

## 4. Dane cenowe

- Pliki Parquet w folderze `data/`, **wersjonowane** (`data/prices/v{YYYYMMDD}/…`, szczegóły w `docs/contract.md` §2.1). Folder jest **poza gitem** i podpięty do kontenera `api` (`./data:/app/data`).
- Wersja danych jest zapisywana przy każdym przebiegu (`backtest_runs.data_version`), więc każdy wynik da się odtworzyć.
- **Wszyscy używają tej samej wersji: `v20261112`.** Jedna osoba pobiera dane, a reszta dostaje spakowany folder `data/` przez wspólny dysk zespołu i rozpakowuje go w katalogu repozytorium.
- **Nie pobieramy danych samodzielnie, nawet za ten sam okres.** Pobranie tego samego zakresu dat w innym dniu może dać inne liczby: Yahoo poprawia dane wstecz, a ceny skorygowane (`adj_*`) przeliczają się po każdej nowej dywidendzie lub splicie. Dwie osoby z „tą samą” wersją mogłyby wtedy dostać różne wyniki tej samej konfiguracji.
- Czy masz te same dane co zespół, sprawdzisz w `data/prices/v20261112/manifest.json` (liczba spółek, zakres dat, lista nieudanych pobrań). Plik powinien być identyczny u wszystkich.
- Nowa wersja danych to nowy folder (`v{data}`). Przejście na nią ustala cały zespół i zapisuje w kontrakcie (§16).

## 5. Wyniki symulacji: SQLite

| | |
|---|---|
| Technologia | **SQLite w trybie WAL**, dostęp przez **SQLAlchemy** (Core) |
| Gdzie | w kontenerze: `/app/results/ptp.sqlite`, na wolumenie Dockera `results` |
| Kto ma dostęp | tylko warstwa `ptp.db.repository` (`Repository`) |
| Git | poza gitem, każdy ma własną bazę |
| Tabele | `backtest_runs`, `trades`, `equity_curve`, `metrics`, `pairs`, `signals` (kontrakt §13, definicje w `src/ptp/db/tables.py`) |

Dlaczego SQLite: wyniki tworzy i czyta jedna osoba na własnym komputerze, a naraz działa jedna symulacja. Serwer bazy danych byłby dodatkową usługą do utrzymania i nic by tu nie wniósł. Tryb WAL pozwala czytać wyniki (API, dashboard) w trakcie zapisu postępu przez wątek symulacji. Usunięcie przebiegu usuwa kaskadowo wszystko, co wyprodukował.

**Ograniczenie trybu WAL.** WAL korzysta z pamięci współdzielonej, więc działa bezpiecznie tylko wtedy, gdy wszystkie programy używające pliku działają w tym samym systemie. Z tego wynikają dwie zasady:

- **Z bazy korzystają tylko programy w kontenerach.** Na Windowsie kontenery Dockera działają w osobnej maszynie wirtualnej, dlatego nie otwieramy tego samego pliku jednocześnie z Windowsa (np. z notebooka) i z kontenera.
- Z tego samego powodu baza **nie leży w folderze z Windowsa podpiętym do kontenera**, tylko na wolumenie Dockera (`results`). Folder z Windowsa trafia do maszyny wirtualnej przez sieciowy system plików, na którym blokady SQLite bywają zawodne.

Przydatne polecenia:

```bash
docker compose cp api:/app/results ./results-backup     # kopia bazy na dysk Windowsa
docker compose down -v                                   # UWAGA: usuwa też wolumen z wynikami
```

Poza Dockerem (testy, praca lokalna) baza leży domyślnie w `results/ptp.sqlite`, a ścieżkę zmienia zmienna `PTP_RESULTS_DB`. To osobny plik, niezależny od bazy w kontenerze.

## 6. Eksperymenty E1–E7

Eksperymenty uruchamiamy **skryptem w kontenerze `api`**, bo wiele konfiguracji naraz wygodniej puścić skryptem niż wyklikiwać w dashboardzie:

```bash
docker compose run --rm api python -m ptp.run experiments/e1_baseline.yaml
docker compose run --rm api python -m ptp.run experiments/e2_*.yaml
```

Każdy plik YAML (`BacktestConfig`) staje się jednym przebiegiem w tej samej bazie, więc jego wynik widać w dashboardzie. Folder `experiments/` jest podpięty do kontenera tylko do odczytu, dlatego nowy plik YAML nie wymaga przebudowy obrazu. Szczegóły: `experiments/README.md`.

## 7. Pozostałe pliki

| Co | Gdzie | Git |
|---|---|---|
| Wytrenowane modele ML | `models/` (w kontenerze `/app/models`, zmienna `PTP_MODELS_DIR`) | poza gitem |
| Ustawienia (porty, ścieżki) | `.env`, wzór w repo: `.env.example` | `.env` poza gitem |
| Konfiguracje eksperymentów | `experiments/*.yaml` | w gicie |

## 8. Co jeszcze nie jest zrobione

- Endpointy `/universes`, `/pairs/discover` i `/backtests/compare` (kontrakt §12) czekają na selekcję par O1 i projekt dashboardu.
- Wygląd dashboardu (strony, wykresy) to kwestia otwarta OQ-2. Obecny `frontend/app.py` jest tylko szkieletem: sprawdza połączenie z API i pokazuje listę przebiegów.
- Silnik zdarzeniowy (`engine: event`) powstaje w fazie F2. Do tego czasu konfiguracja z `engine: event` kończy się błędem 422.
