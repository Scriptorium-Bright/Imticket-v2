#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../../.."

export SEAT_CACHE_APP_TAG=write-back SEAT_CACHE_MODE=COALESCING
export SEAT_CACHE_ISOLATION=TRANSACTION_READ_COMMITTED SEAT_CACHE_WRITE_BACK_POLL_DELAY=10m
export K6_PROFILES_FILE="$PWD/docs/seat-cache/lab/profiles.json" PYTHONDONTWRITEBYTECODE=1
unset K6_SSH_TARGET K6_PROMETHEUS_SSH_PORT
compose=(docker compose -p imticket-seat-cache -f docker-compose.yml -f docs/seat-cache/lab/compose.override.yml -f docs/seat-cache/lab/compose.cache.yml)
binding=$("${compose[@]}" port nginx 80)
if [[ $binding != "127.0.0.1:${SEAT_CACHE_HTTP_PORT:-28080}" ]]; then
  echo 'Unexpected endpoint for the dedicated lab' >&2
  exit 2
fi
export BASE_URL="http://$binding"
export K6_DB_CONTAINER=$("${compose[@]}" ps -q mysql)
if [[ -z $K6_DB_CONTAINER ]]; then
  echo 'Dedicated lab MySQL must be running' >&2
  exit 2
fi
wait_for_app() {
  for attempt in $(seq 1 30); do
    if curl -fsS "$BASE_URL/actuator/health" >/dev/null 2>&1; then return 0; fi
    sleep 2
  done
  return 1
}

umask 077
directory="$PWD/seat-cache-observations/$(date -u +%Y%m%dT%H%M%S%NZ)-v4-recovery"
mkdir -p "$directory"
export SEAT_CACHE_WRITE_BACK_POLL_DELAY=10m
"${compose[@]}" up -d --no-deps --no-build --force-recreate app nginx
wait_for_app
evidence="$directory/recovery.json"
printf 'Recovery artifact: %s\n' "$evidence"
python3 docs/seat-cache/lab/recovery_probe.py stage "$evidence"
date -u +%FT%T.%NZ > "$directory/killed-at.txt"
"${compose[@]}" kill -s SIGKILL app seat-redis
export SEAT_CACHE_WRITE_BACK_POLL_DELAY=100ms
"${compose[@]}" up -d seat-redis
for attempt in $(seq 1 20); do
  if "${compose[@]}" exec -T seat-redis redis-cli ping </dev/null | grep -q PONG; then break; fi
  sleep 1
done
"${compose[@]}" exec -T seat-redis redis-cli DBSIZE </dev/null > "$directory/redis-keys-after-restart.txt"
if [[ $(cat "$directory/redis-keys-after-restart.txt") != 0 ]]; then
  echo 'Expected an empty seat Redis instance after the restart' >&2
  exit 2
fi
"${compose[@]}" up -d --no-deps --no-build --force-recreate app nginx
wait_for_app
for attempt in $(seq 1 20); do
  if python3 docs/seat-cache/lab/recovery_probe.py observe "$evidence"; then
    curl -fsS "$BASE_URL/actuator/prometheus" | awk '/^seat_write_back_/' > "$directory/write-back-after-recovery.prom"
    python3 docs/seat-cache/lab/recovery_probe.py clean "$evidence"
    exit 0
  fi
  sleep 1
done
exit 1
