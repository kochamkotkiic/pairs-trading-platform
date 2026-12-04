# API service: FastAPI + backtester + O1/O2 modules. Built by docker-compose.yml.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first (cached layer), then the code.
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install ".[data,ml,api]"

# Mounted by docker compose: /app/data (Parquet), /app/results (SQLite), /app/models,
# /app/experiments (YAML configs).
ENV PTP_DATA_DIR=/app/data \
    PTP_RESULTS_DB=/app/results/ptp.sqlite \
    PTP_MODELS_DIR=/app/models

EXPOSE 8000

# One process only: the simulation queue lives inside it (no --workers).
CMD ["uvicorn", "ptp.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
