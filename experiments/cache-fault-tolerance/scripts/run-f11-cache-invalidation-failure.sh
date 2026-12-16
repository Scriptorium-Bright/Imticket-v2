#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$repo_dir"
mode=${1:?Usage: run-f11-cache-invalidation-failure.sh <CACHE_ASIDE|WRITE_THROUGH|WRITE_BACK|COALESCING> [repeats]}
repeats=${2:-3}
case "$mode" in
  CACHE_ASIDE) version=v1 ;;
  WRITE_THROUGH) version=v2 ;;
  WRITE_BACK) version=v3 ;;
  COALESCING) version=v4 ;;
  *) echo "F11 applies to V1–V4 seat-cache modes" >&2; exit 2 ;;
esac
[[ $repeats =~ ^[1-9][0-9]*$ ]] || { echo "Repeat count must be positive" >&2; exit 2; }

project=imticket-seat-cache
base_compose=(docker compose -p "$project" -f docker-compose.yml -f docs/seat-cache/lab/compose.override.yml)
compose=("${base_compose[@]}" -f docs/seat-cache/lab/compose.cache.yml)
export PATH="$repo_dir/bin:$PATH"
export SEAT_CACHE_MODE="$mode" SEAT_CACHE_ISOLATION=TRANSACTION_READ_COMMITTED
export SEAT_CACHE_APP_TAG=rerun-1000-1500 SEAT_CACHE_BUILD_CONTEXT=source-write-back
export SEAT_CACHE_HTTP_PORT=28080 SEAT_CACHE_PROMETHEUS_PORT=29090
export SEAT_CACHE_TTL=20s SEAT_CACHE_WRITE_BACK_POLL_DELAY=100ms DB_POOL_MAX_SIZE=30
export BASE_URL=http://127.0.0.1:28080
export K6_PROFILES_FILE="$repo_dir/experiments/cache-fault-tolerance/workloads/fault-profile.json"
export PYTHONDONTWRITEBYTECODE=1 QUEUE_ADMISSIONS_PER_SECOND=25 QUEUE_MAX_ACTIVE=200
export QUEUE_HTTP_WORKERS=128 QUEUE_JOIN_RPS=200 SEAT_MAP_RPS=25 K6_QUEUE_ENABLED=true
unset K6_SSH_TARGET K6_PROMETHEUS_SSH_PORT TEST_ACCESS_TOKEN

cleanup_lab() {
  "${compose[@]}" down --remove-orphans >/tmp/f11-compose-down.log 2>&1 || true
}
trap cleanup_lab EXIT

if pgrep -af 'run-rerun-1000-1500|run-experiment.py|k6 run' | grep -v "$$" >/dev/null; then
  echo "A performance workload is running; refusing F11" >&2
  exit 2
fi
image="imticket-seat-cache-app:${SEAT_CACHE_APP_TAG}"
if ! docker image inspect "$image" >/dev/null 2>&1; then "${base_compose[@]}" build app queue queue2; fi
"${compose[@]}" up -d mysql rabbitmq mailpit redis queue queue2 seat-redis prometheus
"${compose[@]}" up -d --force-recreate app nginx
mysql=$("${compose[@]}" ps -q mysql)
app=$("${compose[@]}" ps -q app)
redis_id=$("${compose[@]}" ps -q seat-redis)
for target in "$mysql" "$app" "$redis_id"; do
  [[ -n $target ]] || { echo "Dedicated F11 lab container missing" >&2; exit 2; }
  [[ $(docker inspect "$target" --format '{{index .Config.Labels "com.docker.compose.project"}}') == "$project" ]] || {
    echo "Unexpected Compose project label: $target" >&2; exit 2;
  }
done
export K6_DB_CONTAINER="$mysql"
ready=false
for _ in $(seq 1 120); do
  if curl --silent --show-error --fail "$BASE_URL/actuator/health" >/dev/null 2>&1; then ready=true; break; fi
  sleep 2
done
[[ $ready == true ]] || { "${compose[@]}" logs --tail=120 app mysql; exit 1; }

artifact_root="$repo_dir/experiments/cache-fault-tolerance/raw-results/f11-cache-invalidation-failure/$version/RC"
mkdir -p "$artifact_root"
umask 077
for repeat in $(seq 1 "$repeats"); do
  artifact="$artifact_root/$(date -u +%Y%m%dT%H%M%SZ)-run-$repeat"
  mkdir -m 700 "$artifact"
  {
    printf 'started_at_utc=%s\nmode=%s\nisolation=RC\nrepeat=%s\nseat_cache_ttl=20s\n' \
      "$(date -u +%FT%T.%NZ)" "$mode" "$repeat"
    "${compose[@]}" ps
    docker inspect "$app" --format 'app_image={{.Image}} app_container={{.Id}}'
    docker inspect "$mysql" --format 'mysql_image={{.Image}} mysql_container={{.Id}}'
    docker inspect "$redis_id" --format 'seat_redis_image={{.Image}} container={{.Id}}'
    docker exec "$mysql" sh -ec 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -u root -e "SELECT @@version, @@global.transaction_isolation, @@innodb_flush_log_at_trx_commit, @@sync_binlog;"'
  } > "$artifact/preflight.txt" 2>&1
  jobs=$(docker exec "$mysql" sh -ec 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -u root -N imticket -e "SELECT COUNT(*) FROM seat_projection_job;"')
  [[ $jobs == 0 ]] || { echo "Projection queue must be empty before F11; found $jobs" >&2; exit 2; }
  set +e
  python3 experiments/cache-fault-tolerance/scripts/cache_invalidation_failure_probe.py "$artifact" \
    --repeat "$repeat" 2>&1 | tee "$artifact/runner.log"
  result_status=${PIPESTATUS[0]}
  set -e
  printf '%s\n' "$result_status" > "$artifact/runner-exit-code.txt"
  printf 'finished_at_utc=%s\n' "$(date -u +%FT%T.%NZ)" >> "$artifact/preflight.txt"
  if [[ $result_status -ne 0 ]]; then
    echo "F11 inconclusive/failed at $artifact; preserving evidence" >&2
    exit "$result_status"
  fi
done
echo "F11 cache invalidation failure completed: $artifact_root"
