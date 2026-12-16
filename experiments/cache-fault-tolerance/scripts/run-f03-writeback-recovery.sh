#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$repo_dir"
mode=${1:?Usage: run-f03-writeback-recovery.sh <WRITE_BACK|COALESCING> [repeats] [RR|RC]}
repeats=${2:-3}
isolation=${3:-RC}
case "$mode" in
  WRITE_BACK) version=v3 ;;
  COALESCING) version=v4 ;;
  *) echo "F03 applies only to write-back modes" >&2; exit 2 ;;
esac
case "$isolation" in
  RR) isolation_value=TRANSACTION_REPEATABLE_READ ;;
  RC) isolation_value=TRANSACTION_READ_COMMITTED ;;
  *) echo "Isolation must be RR or RC" >&2; exit 2 ;;
esac
if [[ ! $repeats =~ ^[1-9][0-9]*$ ]]; then
  echo "Repeat count must be a positive integer" >&2
  exit 2
fi

project=imticket-seat-cache
base_compose=(docker compose -p "$project" -f docker-compose.yml -f docs/seat-cache/lab/compose.override.yml)
compose=("${base_compose[@]}" -f docs/seat-cache/lab/compose.cache.yml)
export PATH="$repo_dir/bin:$PATH"
export SEAT_CACHE_MODE="$mode"
export SEAT_CACHE_ISOLATION="$isolation_value"
export SEAT_CACHE_APP_TAG=rerun-1000-1500
export SEAT_CACHE_BUILD_CONTEXT=source-write-back
export SEAT_CACHE_HTTP_PORT=28080
export SEAT_CACHE_PROMETHEUS_PORT=29090
export SEAT_CACHE_TTL=2s
export SEAT_CACHE_WRITE_BACK_POLL_DELAY=10m
export DB_POOL_MAX_SIZE=30
export BASE_URL=http://127.0.0.1:28080
export K6_DB_CONTAINER=$("${base_compose[@]}" ps -q mysql)
export K6_PROFILES_FILE="$repo_dir/experiments/cache-fault-tolerance/workloads/fault-profile.json"
export PYTHONDONTWRITEBYTECODE=1
unset K6_SSH_TARGET K6_PROMETHEUS_SSH_PORT TEST_ACCESS_TOKEN

if [[ -z $K6_DB_CONTAINER ]]; then
  echo "Dedicated lab MySQL is not running" >&2
  exit 2
fi
if pgrep -af 'run-rerun-1000-1500|run-experiment.py|k6 run' | grep -v "$$" >/dev/null; then
  echo "A performance workload is still running; refusing fault injection" >&2
  exit 2
fi

wait_for_app() {
  for _ in $(seq 1 60); do
    if curl --silent --show-error --fail "$BASE_URL/actuator/health" >/dev/null 2>&1; then
      return 0
    fi
    sleep 2
  done
  return 1
}

wait_for_redis() {
  for _ in $(seq 1 30); do
    if "${compose[@]}" exec -T seat-redis redis-cli PING </dev/null 2>/dev/null | grep -q PONG; then
      return 0
    fi
    sleep 1
  done
  return 1
}

artifact_root="$repo_dir/experiments/cache-fault-tolerance/raw-results/f03-writeback-recovery/$version/$isolation"
mkdir -p "$artifact_root"
umask 077
for repeat in $(seq 1 "$repeats"); do
  run_id="$(date -u +%Y%m%dT%H%M%SZ)-run-$repeat"
  artifact="$artifact_root/$run_id"
  mkdir -m 700 "$artifact"
  cleanup_credentials() {
    rm -f "$artifact"/tokens-*.local.json "$artifact/recovery-accounts.local.json" \
      "$artifact/recovery-accounts.local.json.lock"
  }
  trap cleanup_credentials EXIT

  export SEAT_CACHE_WRITE_BACK_POLL_DELAY=10m
  "${compose[@]}" up -d --force-recreate app nginx seat-redis > "$artifact/start-before.log" 2>&1
  if ! wait_for_app || ! wait_for_redis; then
    "${compose[@]}" logs --tail=120 app seat-redis > "$artifact/start-failure.log" 2>&1 || true
    exit 1
  fi
  app=$("${compose[@]}" ps -q app)
  seat_redis=$("${compose[@]}" ps -q seat-redis)
  mysql=$K6_DB_CONTAINER
  for target in "$app" "$seat_redis" "$mysql"; do
    [[ -n $target ]] || { echo "Missing dedicated lab container" >&2; exit 2; }
    label=$(docker inspect "$target" --format '{{index .Config.Labels "com.docker.compose.project"}}')
    [[ $label == "$project" ]] || { echo "Unexpected Compose project label: $target" >&2; exit 2; }
  done

  {
    printf 'started_at_utc=%s\nmode=%s\nisolation=%s\nrepeat=%s\n' \
      "$(date -u +%FT%T.%NZ)" "$mode" "$isolation" "$repeat"
    "${compose[@]}" ps
    docker inspect "$app" --format 'app_image_id={{.Image}} app_container={{.Id}}'
    docker inspect "$seat_redis" --format 'seat_redis_image_id={{.Image}} seat_redis_container={{.Id}}'
    docker exec "$mysql" sh -ec 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -u root -e "SELECT @@version, @@global.transaction_isolation, @@innodb_flush_log_at_trx_commit, @@sync_binlog;"'
  } > "$artifact/preflight.txt" 2>&1
  if [[ $(docker exec "$mysql" sh -ec 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -u root -N imticket -e "SELECT COUNT(*) FROM seat_projection_job;"') != 0 ]]; then
    echo "Projection job queue must be empty before the next trial" >&2
    exit 2
  fi

  evidence="$artifact/recovery.json"
  python3 docs/seat-cache/lab/recovery_probe.py stage "$evidence" \
    2>&1 | tee "$artifact/stage.log"
  printf 'crash_injected_at=%s\n' "$(date -u +%FT%T.%NZ)" > "$artifact/fault-timestamps.txt"
  "${compose[@]}" kill -s SIGKILL app seat-redis > "$artifact/kill.log" 2>&1
  export SEAT_CACHE_WRITE_BACK_POLL_DELAY=100ms
  "${compose[@]}" up -d seat-redis > "$artifact/redis-restart.log" 2>&1
  if ! wait_for_redis; then
    echo "seat Redis did not recover" >&2
    exit 1
  fi
  "${compose[@]}" exec -T seat-redis redis-cli DBSIZE </dev/null > "$artifact/redis-keys-after-restart.txt"
  if [[ $(cat "$artifact/redis-keys-after-restart.txt") != 0 ]]; then
    echo "Redis data loss check expected an empty seat Redis" >&2
    exit 1
  fi
  "${compose[@]}" up -d --no-deps --force-recreate app nginx > "$artifact/app-restart.log" 2>&1
  if ! wait_for_app; then
    "${compose[@]}" logs --tail=120 app > "$artifact/app-start-failure.log" 2>&1 || true
    exit 1
  fi

  verified=false
  for _ in $(seq 1 30); do
    if python3 docs/seat-cache/lab/recovery_probe.py observe "$evidence" \
      > "$artifact/observe.log" 2>&1; then
      verified=true
      break
    fi
    sleep 1
  done
  if [[ $verified != true ]]; then
    echo "Recovery assertions failed; preserve fixture and raw evidence at $artifact" >&2
    exit 1
  fi
  curl --silent --show-error --fail "$BASE_URL/actuator/prometheus" \
    | grep '^seat_write_back_' > "$artifact/write-back-after-recovery.prom" || true
  python3 docs/seat-cache/lab/recovery_probe.py clean "$evidence" \
    2>&1 | tee "$artifact/cleanup.log"
  rm -f "$artifact"/tokens-*.local.json "$artifact/recovery-accounts.local.json" \
    "$artifact/recovery-accounts.local.json.lock"
  trap - EXIT
  app=$("${compose[@]}" ps -q app)
  docker logs --timestamps "$app" > "$artifact/app-container.log" 2>&1 || true
  printf 'finished_at_utc=%s\n' "$(date -u +%FT%T.%NZ)" >> "$artifact/preflight.txt"
done
echo "F03 completed: $artifact_root"
