# Reproducible runtime for the whole pipeline: ingest -> dbt warehouse -> analyses.
#   docker build -t nyc-mobility .
#   docker run --rm -v "$PWD/data:/app/data" nyc-mobility                       # monthly refresh (all assets)
#   docker run --rm -p 3000:3000 -v "$PWD/data:/app/data" nyc-mobility ui       # Dagster UI at http://localhost:3000
FROM python:3.13-slim

RUN apt-get update && apt-get install -y --no-install-recommends curl libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY pipeline/ pipeline/
COPY dbt/ dbt/
COPY orchestration/ orchestration/
COPY analysis/*.py analysis/
COPY docker/entrypoint.sh /entrypoint.sh
RUN cd dbt && dbt parse --profiles-dir . && chmod +x /entrypoint.sh

ENV DAGSTER_HOME=/app/data/dagster NM_RULES=v2 NM_WORKERS=2
VOLUME /app/data
ENTRYPOINT ["/entrypoint.sh"]
CMD ["refresh"]
