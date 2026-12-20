# Frontend service: Streamlit dashboard. It talks to the API over HTTP only, so it
# does not install the ptp package. Keep versions in sync with [frontend] in pyproject.toml.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN pip install "streamlit>=1.50" "plotly>=5.20" "requests>=2.31" "pandas>=2.2" "pyyaml>=6.0"

COPY .streamlit ./.streamlit
COPY frontend ./frontend

EXPOSE 8501

CMD ["streamlit", "run", "frontend/app.py", "--server.address=0.0.0.0", "--server.port=8501", "--browser.gatherUsageStats=false"]
