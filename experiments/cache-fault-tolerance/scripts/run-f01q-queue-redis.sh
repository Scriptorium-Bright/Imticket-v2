#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$repo_dir"
mode=${1:?Usage: run-f01q-queue-redis.sh <OFF|CACHE_ASIDE|WRITE_THROUGH|WRITE_BACK|COALESCING> [repeats] [RR|RC]}
repeats=${2:-3}
isolation=${3:-RC}
case "$mode" in OFF|CACHE_ASIDE|WRITE_THROUGH|WRITE_BACK|COALESCING) ;; *) echo "Unsupported mode: $mode" >&2; exit 2 ;; esac
case "$isolation" in RR) isolation_value=TRANSACTION_REPEATABLE_READ ;; RC) isolation_value=TRANSACTION_READ_COMMITTED ;; *) echo "Isolation must be RR or RC" >&2; exit 2 ;; esac
[[ $repeats =~ ^[1-9][0-9]*$ ]] || { echo "Repeat count must be positive" >&2; exit 2; }

project=imticket-seat-cache
base_compose=(docker compose -p "$project" -f docker-compose.yml -f docs/seat-cache/lab/compose.override.yml)
cache_compose=("${base_compose[@]}" -f docs/seat-cache/lab/compose.cache.yml)
export PATH="$repo_dir/bin:$PATH"
export SEAT_CACHE_MODE="$mode" SEAT_CACHE_ISOLATION="$isolation_value"
export SEAT_CACHE_APP_TAG=rerun-1000-1500 SEAT_CACHE_BUILD_CONTEXT=source-write-back
export SEAT_CACHE_HTTP_PORT=28080 SEAT_CACHE_PROMETHEUS_PORT=29090
export SEAT_CACHE_TTL=2s SEAT_CACHE_WRITE_BACK_POLL_DELAY=100ms DB_POOL_MAX_SIZE=30
export BASE_URL=http://127.0.0.1:28080
export K6_PROFILES_FILE="$repo_dir/experiments/cache-fault-tolerance/workloads/fault-profile.json"
export PYTHONDONTWRITEBYTECODE=1 QUEUE_ADMISSIONS_PER_SECOND=25 QUEUE_MAX_ACTIVE=200
export QUEUE_HTTP_WORKERS=128 QUEUE_JOIN_RPS=200 SEAT_MAP_RPS=25
export K6_QUEUE_ENABLED=true
unset K6_SSH_TARGET K6_PROMETHEUS_SSH_PORT TEST_ACCESS_TOKEN

if pgrep -af 'run-rerun-1000-1500|run-experiment.py|k6 run' | grep -v "$$" >/dev/null; then
  echo "A performance workload is running; refusing F01-Q" >&2
  exit 2
fi
image="imticket-seat-cache-app:${SEAT_CACHE_APP_TAG}"
if ! docker image inspect "$image" >/dev/null 2>&1; then "${base_compose[@]}" build app; fi
"${base_compose[@]}" up -d mysql rabbitmq mailpit redis queue queue2
mysql=$("${base_compose[@]}" ps -q mysql)
queue_redis=$("${base_compose[@]}" ps -q redis)
[[ -n $mysql && -n $queue_redis ]] || { echo "Dedicated MySQL/Queue Redis is missing" >&2; exit 2; }
export K6_DB_CONTAINER="$mysql"
for target in "$mysql" "$queue_redis"; do
  [[ $(docker inspect "$target" --format '{{index .Config.Labels "com.docker.compose.project"}}') == "$project" ]] || {
    echo "Unexpected Compose project container: $target" >&2; exit 2;
  }
done

if [[ $mode == OFF ]]; then
  seat_redis=$("${cache_compose[@]}" ps -q seat-redis)
  if [[ -n $seat_redis ]]; then docker stop "$seat_redis" >/dev/null 2>&1 || true; fi
  "${base_compose[@]}" up -d --force-recreate app nginx prometheus
else
  "${cache_compose[@]}" up -d --force-recreate app nginx prometheus seat-redis
fi
ensure_queue_redis_running() { docker start "$queue_redis" >/dev/null 2>&1 || true; }
trap ensure_queue_redis_running EXIT INT TERM
ready=false
for _ in $(seq 1 120); do
  if curl --silent --show-error --fail "$BASE_URL/actuator/health" >/dev/null 2>&1; then ready=true; break; fi
  sleep 2
done
if [[ $ready != true ]]; then "${base_compose[@]}" ps; "${base_compose[@]}" logs --tail=120 app queue queue2 redis; exit 1; fi
app=$("${base_compose[@]}" ps -q app)
for target in "$app" "$mysql" "$queue_redis"; do
  [[ $(docker inspect "$target" --format '{{index .Config.Labels "com.docker.compose.project"}}') == "$project" ]] || {
    echo "Unexpected Compose project container: $target" >&2; exit 2;
  }
done
docker exec "$mysql" sh -ec 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -u root -N -e "SELECT COUNT(*), COALESCE(GROUP_CONCAT(DISTINCT v.VARIABLE_VALUE ORDER BY v.VARIABLE_VALUE), \"none\") FROM performance_schema.threads t JOIN performance_schema.variables_by_thread v ON v.THREAD_ID=t.THREAD_ID WHERE t.PROCESSLIST_USER=\"imticket\" AND v.VARIABLE_NAME=\"transaction_isolation\";"' > /tmp/f01q-session-isolation.txt
expected=REPEATABLE-READ
if [[ $isolation == RC ]]; then expected=READ-COMMITTED; fi
grep -Fq "$expected" /tmp/f01q-session-isolation.txt || { echo "App sessions do not confirm $expected" >&2; exit 1; }
if [[ $mode == WRITE_BACK || $mode == COALESCING ]]; then
  jobs=$(docker exec "$mysql" sh -ec 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -u root -N imticket -e "SELECT COUNT(*) FROM seat_projection_job;"')
  [[ $jobs == 0 ]] || { echo "Projection queue must be empty before F01-Q; found $jobs" >&2; exit 2; }
fi

version=v0
case "$mode" in CACHE_ASIDE) version=v1 ;; WRITE_THROUGH) version=v2 ;; WRITE_BACK) version=v3 ;; COALESCING) version=v4 ;; esac
artifact_root="$repo_dir/experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/$version/$isolation"
mkdir -p "$artifact_root"
umask 077
for repeat in $(seq 1 "$repeats"); do
  run_id="$(date -u +%Y%m%dT%H%M%SZ)-run-$repeat"
  artifact="$artifact_root/$run_id"
  mkdir -m 700 "$artifact"
  {
    printf 'started_at_utc=%s\nmode=%s\nisolation=%s\nrepeat=%s\n' "$(date -u +%FT%T.%NZ)" "$mode" "$isolation" "$repeat"
    "${base_compose[@]}" ps
    docker inspect "$app" --format 'app_image_id={{.Image}} app_container={{.Id}}'
    docker inspect "$mysql" --format 'mysql_image_id={{.Image}} mysql_container={{.Id}}'
    docker inspect "$queue_redis" --format 'queue_redis_image_id={{.Image}} container={{.Id}}'
    docker exec "$queue_redis" redis-cli INFO persistence | sed -n '1,18p'
    cat /tmp/f01q-session-isolation.txt
  } > "$artifact/preflight.txt" 2>&1
  set +e
  python3 experiments/cache-fault-tolerance/scripts/queue_redis_probe.py "$artifact" \
    --repeat "$repeat" --redis-container "$queue_redis" 2>&1 | tee "$artifact/runner.log"
  result_status=${PIPESTATUS[0]}
  set -e
  printf '%s\n' "$result_status" > "$artifact/runner-exit-code.txt"
  ensure_queue_redis_running
  if ! docker exec "$queue_redis" redis-cli PING | grep -q PONG; then
    echo "Queue Redis did not recover after F01-Q; preserving evidence at $artifact" >&2
    exit 1
  fi
  app=$("${base_compose[@]}" ps -q app)
  docker logs --timestamps "$app" > "$artifact/app-container.log" 2>&1 || true
  queue=$("${base_compose[@]}" ps -q queue)
  queue2=$("${base_compose[@]}" ps -q queue2)
  docker logs --timestamps "$queue" > "$artifact/queue-container.log" 2>&1 || true
  docker logs --timestamps "$queue2" > "$artifact/queue2-container.log" 2>&1 || true
  printf 'finished_at_utc=%s\n' "$(date -u +%FT%T.%NZ)" >> "$artifact/preflight.txt"
  if [[ $result_status -ne 0 ]]; then
    echo "F01-Q failed at $artifact; preserving evidence" >&2
    exit "$result_status"
  fi
done
ensure_queue_redis_running
trap - EXIT INT TERM
echo "F01-Q completed: $artifact_root"
