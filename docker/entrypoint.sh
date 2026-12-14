#!/bin/sh
set -e
mkdir -p "$DAGSTER_HOME"
case "$1" in
  refresh) exec dagster job execute -f orchestration/definitions.py -j monthly_refresh ;;
  ui)      exec dagster dev -f orchestration/definitions.py -h 0.0.0.0 -p 3000 ;;
  dbt)     shift; cd dbt && exec dbt "$@" --profiles-dir . ;;
  *)       exec "$@" ;;
esac
