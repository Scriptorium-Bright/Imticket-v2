#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$repo_dir"
mode=${1:?Usage: run-f01-seat-redis.sh <CACHE_ASIDE|WRITE_THROUGH|WRITE_BACK|COALESCING> [repeats]}
repeats=${2:-3}
case "$mode" in
  CACHE_ASIDE) version=v1 ;;
  WRITE_THROUGH) version=v2 ;;
  WRITE_BACK) version=v3 ;;
  COALESCING) version=v4 ;;
  *) echo "Unsupported F01 seat-cache mode: $mode" >&2; exit 2 ;;
esac
if [[ ! $repeats =~ ^[1-9][0-9]*$ ]]; then
  echo "Repeat count must be a positive integer" >&2
  exit 2
fi

project=imticket-seat-cache
compose=(docker compose -p "$project" -f docker-compose.yml \
  -f docs/seat-cache/lab/compose.override.yml -f docs/seat-cache/lab/compose.cache.yml)
export PATH="$repo_dir/bin:$PATH"
export SEAT_CACHE_MODE="$mode"
export SEAT_CACHE_ISOLATION=TRANSACTION_READ_COMMITTED
export SEAT_CACHE_APP_TAG=rerun-1000-1500
export SEAT_CACHE_BUILD_CONTEXT=source-write-back
export SEAT_CACHE_HTTP_PORT=28080
export SEAT_CACHE_PROMETHEUS_PORT=29090
export SEAT_CACHE_TTL=2s
export SEAT_CACHE_WRITE_BACK_POLL_DELAY=100ms
export DB_POOL_MAX_SIZE=30
export BASE_URL=http://127.0.0.1:28080
export K6_DB_CONTAINER=$("${compose[@]}" ps -q mysql)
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

"${compose[@]}" up -d --force-recreate app seat-redis nginx prometheus
app=$("${compose[@]}" ps -q app)
redis=$("${compose[@]}" ps -q seat-redis)
for target in "$app" "$redis" "$K6_DB_CONTAINER"; do
  [[ -n $target ]] || { echo "Missing dedicated lab container" >&2; exit 2; }
  label=$(docker inspect "$target" --format '{{index .Config.Labels "com.docker.compose.project"}}')
  [[ $label == "$project" ]] || { echo "Unexpected Compose project label: $target" >&2; exit 2; }
done

ready=false
for _ in $(seq 1 60); do
  if curl --silent --show-error --fail "$BASE_URL/actuator/health" >/dev/null 2>&1; then
    ready=true
    break
  fi
  sleep 2
done
if [[ $ready != true ]]; then
  "${compose[@]}" logs --tail=120 app seat-redis
  exit 1
fi

artifact_root="$repo_dir/experiments/cache-fault-tolerance/raw-results/f01-seat-redis/$version"
mkdir -p "$artifact_root"
umask 077
for repeat in $(seq 1 "$repeats"); do
  run_id="$(date -u +%Y%m%dT%H%M%SZ)-run-$repeat"
  artifact="$artifact_root/$run_id"
  mkdir -m 700 "$artifact"
  {
    printf 'started_at_utc=%s\n' "$(date -u +%FT%T.%NZ)"
    printf 'mode=%s\nversion=%s\nrepeat=%s\n' "$mode" "$version" "$repeat"
    "${compose[@]}" ps
    docker inspect "$app" --format 'app_image_id={{.Image}} app_container={{.Id}}'
    docker inspect "$redis" --format 'seat_redis_image_id={{.Image}} seat_redis_container={{.Id}}'
    docker exec "$K6_DB_CONTAINER" mysql --version
    docker exec "$redis" redis-cli CONFIG GET appendonly appendfsync save maxmemory maxmemory-policy
  } > "$artifact/preflight.txt" 2>&1
  docker exec "$redis" redis-cli FLUSHDB > "$artifact/seat-redis-before.txt"

  set +e
  python3 experiments/cache-fault-tolerance/scripts/fault_probe.py "$artifact" \
    --repeat "$repeat" 2>&1 | tee "$artifact/run.log"
  result_status=${PIPESTATUS[0]}
  set -e
  printf '%s\n' "$result_status" > "$artifact/runner-exit-code.txt"
  app=$("${compose[@]}" ps -q app)
  docker logs --timestamps "$app" > "$artifact/app-container.log" 2>&1 || true
  grep -n -E -B4 -A16 \
    'Unexpected error|scheduled task|Lock wait timeout|Deadlock found|TransactionSystemException|PessimisticLock|LockAcquisition|seat\.write\.back|ERROR' \
    "$artifact/app-container.log" > "$artifact/app-exceptions.log" || true
  printf 'finished_at_utc=%s\n' "$(date -u +%FT%T.%NZ)" >> "$artifact/preflight.txt"
  if [[ $result_status -ne 0 ]]; then
    echo "F01 failed at $artifact; stop here and preserve the fixture and raw evidence" >&2
    exit "$result_status"
  fi
done
echo "F01 completed: $artifact_root"
