# Eksperymenty

Jeden plik YAML = jedna konfiguracja `BacktestConfig` (`docs/contract.md` §7) = jeden zapisany przebieg. Konwencja nazw: `e1_baseline.yaml`, `e2_ml_t055.yaml` itd. (eksperymenty E1–E7).

Eksperymenty uruchamiamy skryptem w kontenerze API, dzięki czemu wyniki trafiają do tej samej bazy, którą pokazuje dashboard. Wiele konfiguracji naraz jest wygodniej puścić skryptem niż wyklikiwać:

```bash
docker compose run --rm api python -m ptp.run experiments/e1_baseline.yaml
docker compose run --rm api python -m ptp.run experiments/e2_*.yaml    # kilka po kolei
```

Folder jest podpięty do kontenera tylko do odczytu (`./experiments:/app/experiments:ro`), więc nowy plik YAML nie wymaga przebudowy obrazu.

Uwaga: nie uruchamiaj eksperymentu w kontenerze, gdy w tym samym czasie API wykonuje symulację z dashboardu. Oba procesy piszą wtedy do jednej bazy. SQLite (WAL) to obsłuży, ale obie symulacje będą konkurować o procesor.
