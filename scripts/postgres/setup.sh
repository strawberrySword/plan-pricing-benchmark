#!/usr/bin/env bash
# Phase 2 orchestration. Idempotent: re-running re-applies schema (DROP IF
# EXISTS at the top of 01_schema.sql) and re-loads. PG data lives in the
# named docker volume `bd-pgdata` — `docker compose down -v` to wipe.
#
# Usage:
#   scripts/postgres/setup.sh up           # boot PG (and wait for healthy)
#   scripts/postgres/setup.sh schema       # apply DDL
#   scripts/postgres/setup.sh load         # COPY everything
#   scripts/postgres/setup.sh indexes      # post-load indexes + ANALYZE
#   scripts/postgres/setup.sh verify       # row counts + sizes
#   scripts/postgres/setup.sh all          # filter + everything above
#   scripts/postgres/setup.sh psql         # interactive psql
#   scripts/postgres/setup.sh down         # stop the container (keeps volume)
#   scripts/postgres/setup.sh nuke         # stop + delete the named volume
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
COMPOSE=(docker compose -f "$ROOT/docker/docker-compose.yml" -p big-data-final)

PSQL=(docker exec -i bd-pg psql -U bench -d bench -v ON_ERROR_STOP=1)

step() { echo; echo "=== $* ==="; }

ensure_up() {
  if ! docker ps --format '{{.Names}}' | grep -q '^bd-pg$'; then
    "${COMPOSE[@]}" up -d
  fi
  echo "waiting for postgres health ..."
  for _ in $(seq 1 60); do
    status=$(docker inspect --format '{{.State.Health.Status}}' bd-pg 2>/dev/null || echo unknown)
    if [ "$status" = "healthy" ]; then return; fi
    sleep 2
  done
  echo "postgres did not become healthy in time" >&2
  docker logs --tail 80 bd-pg >&2 || true
  exit 1
}

cmd_up()      { ensure_up; }

cmd_filter() {
  step "filter raw CDC CSVs (year=2026 + IS_ACTIVE)"
  python3 "$ROOT/scripts/postgres/filter_cdc.py"
}

cmd_schema() {
  ensure_up
  step "regenerate col_per_age DDL"
  python3 "$ROOT/scripts/postgres/gen_col_per_age_ddl.py"
  step "apply 01_schema.sql + 01b_col_per_age.sql"
  "${PSQL[@]}" -f /sql/01_schema.sql
  "${PSQL[@]}" -f /sql/01b_col_per_age.sql
}

cmd_load() {
  ensure_up
  step "COPY all CSVs (this is the long one — row_per_age is 14 GB / 267M rows)"
  "${PSQL[@]}" -f /sql/02_load.sql
}

cmd_indexes() {
  ensure_up
  step "build indexes + ANALYZE"
  "${PSQL[@]}" -f /sql/03_indexes.sql
}

cmd_verify() {
  ensure_up
  step "verify row counts + storage sizes"
  "${PSQL[@]}" -f /sql/04_verify.sql
}

cmd_psql()  { ensure_up; docker exec -it bd-pg psql -U bench -d bench; }
cmd_down()  { "${COMPOSE[@]}" down; }
cmd_nuke()  { "${COMPOSE[@]}" down -v; }

cmd_all() {
  cmd_filter
  cmd_up
  cmd_schema
  cmd_load
  cmd_indexes
  cmd_verify
}

case "${1:-help}" in
  up)       cmd_up ;;
  filter)   cmd_filter ;;
  schema)   cmd_schema ;;
  load)     cmd_load ;;
  indexes)  cmd_indexes ;;
  verify)   cmd_verify ;;
  psql)     cmd_psql ;;
  down)     cmd_down ;;
  nuke)     cmd_nuke ;;
  all)      cmd_all ;;
  *) echo "usage: $0 {up|filter|schema|load|indexes|verify|psql|down|nuke|all}"; exit 1 ;;
esac
