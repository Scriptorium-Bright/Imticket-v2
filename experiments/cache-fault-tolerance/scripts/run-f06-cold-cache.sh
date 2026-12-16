#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$repo_dir"
mode=${1:?Usage: run-f06-cold-cache.sh <OFF|CACHE_ASIDE|WRITE_THROUGH|WRITE_BACK|COALESCING> [repeats] [RR|RC] [concurrency]}
repeats=${2:-3}
isolation=${3:-RC}
concurrency=${4:-64}
case "$mode" in OFF|CACHE_ASIDE|WRITE_THROUGH|WRITE_BACK|COALESCING) ;; *) echo "Unsupported mode: $mode" >&2; exit 2 ;; esac
case "$isolation" in RR) isolation_value=TRANSACTION_REPEATABLE_READ ;; RC) isolation_value=TRANSACTION_READ_COMMITTED ;; *) echo "Isolation must be RR or RC" >&2; exit 2 ;; esac
[[ $repeats =~ ^[1-9][0-9]*$ ]] || { echo "Repeat count must be positive" >&2; exit 2; }
[[ $concurrency =~ ^[1-9][0-9]*$ ]] && (( concurrency >= 2 && concurrency <= 200 )) || { echo "Concurrency must be between 2 and 200" >&2; exit 2; }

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
export QUEUE_HTTP_WORKERS=128 QUEUE_JOIN_RPS=200 SEAT_MAP_RPS=1000 K6_QUEUE_ENABLED=true
unset K6_SSH_TARGET K6_PROMETHEUS_SSH_PORT TEST_ACCESS_TOKEN

if pgrep -af 'run-rerun-1000-1500|run-experiment.py|k6 run' | grep -v "$$" >/dev/null; then echo "A performance workload is running; refusing F06" >&2; exit 2; fi
image="imticket-seat-cache-app:${SEAT_CACHE_APP_TAG}"
if ! docker image inspect "$image" >/dev/null 2>&1; then "${base_compose[@]}" build app; fi
"${base_compose[@]}" up -d mysql rabbitmq mailpit redis queue queue2
mysql=$("${base_compose[@]}" ps -q mysql)
queue_redis=$("${base_compose[@]}" ps -q redis)
[[ -n $mysql && -n $queue_redis ]] || { echo "Dedicated lab MySQL/Queue Redis is missing" >&2; exit 2; }
export K6_DB_CONTAINER="$mysql"
for target in "$mysql" "$queue_redis"; do
  [[ $(docker inspect "$target" --format '{{index .Config.Labels "com.docker.compose.project"}}') == "$project" ]] || { echo "Unexpected Compose container project" >&2; exit 2; }
done

if [[ $mode == OFF ]]; then
  seat_redis=$("${cache_compose[@]}" ps -q seat-redis)
  if [[ -n $seat_redis ]]; then docker stop "$seat_redis" >/dev/null 2>&1 || true; fi
  "${base_compose[@]}" up -d --force-recreate app nginx prometheus
else
  "${cache_compose[@]}" up -d --force-recreate app nginx prometheus seat-redis
fi
ready=false
for _ in $(seq 1 120); do
  if curl --silent --show-error --fail "$BASE_URL/actuator/health" >/dev/null 2>&1; then ready=true; break; fi
  sleep 2
done
if [[ $ready != true ]]; then "${base_compose[@]}" ps; "${base_compose[@]}" logs --tail=120 app mysql; exit 1; fi
app=$("${base_compose[@]}" ps -q app)
nginx=$("${base_compose[@]}" ps -q nginx)
for target in "$app" "$nginx"; do
  [[ $(docker inspect "$target" --format '{{index .Config.Labels "com.docker.compose.project"}}') == "$project" ]] || { echo "Unexpected Compose container project" >&2; exit 2; }
done
docker exec "$nginx" nginx -T > /tmp/f06-effective-nginx.txt 2>&1
grep -Fq 'rate=1000r/s' /tmp/f06-effective-nginx.txt || { echo "F06 requires effective Nginx rate 1000r/s" >&2; exit 1; }
docker exec "$mysql" sh -ec 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -u root -N -e "SELECT COUNT(*), COALESCE(GROUP_CONCAT(DISTINCT v.VARIABLE_VALUE ORDER BY v.VARIABLE_VALUE), \"none\") FROM performance_schema.threads t JOIN performance_schema.variables_by_thread v ON v.THREAD_ID=t.THREAD_ID WHERE t.PROCESSLIST_USER=\"imticket\" AND v.VARIABLE_NAME=\"transaction_isolation\";"' > /tmp/f06-session-isolation.txt
expected=REPEATABLE-READ
if [[ $isolation == RC ]]; then expected=READ-COMMITTED; fi
grep -Fq "$expected" /tmp/f06-session-isolation.txt || { echo "App sessions do not confirm $expected" >&2; exit 1; }
if [[ $mode == WRITE_BACK || $mode == COALESCING ]]; then
  jobs=$(docker exec "$mysql" sh -ec 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -u root -N imticket -e "SELECT COUNT(*) FROM seat_projection_job;"')
  [[ $jobs == 0 ]] || { echo "Projection queue must be empty before F06; found $jobs" >&2; exit 2; }
fi

version=v0
case "$mode" in CACHE_ASIDE) version=v1 ;; WRITE_THROUGH) version=v2 ;; WRITE_BACK) version=v3 ;; COALESCING) version=v4 ;; esac
artifact_root="$repo_dir/experiments/cache-fault-tolerance/raw-results/f06-cold-cache/$version/$isolation"
mkdir -p "$artifact_root"
umask 077
for repeat in $(seq 1 "$repeats"); do
  run_id="$(date -u +%Y%m%dT%H%M%SZ)-run-$repeat"
  artifact="$artifact_root/$run_id"
  mkdir -m 700 "$artifact"
  {
    printf 'started_at_utc=%s\nmode=%s\nisolation=%s\nrepeat=%s\nconcurrency=%s\nSEAT_MAP_RPS=%s\n' \
      "$(date -u +%FT%T.%NZ)" "$mode" "$isolation" "$repeat" "$concurrency" "$SEAT_MAP_RPS"
    "${base_compose[@]}" ps
    docker inspect "$app" --format 'app_image_id={{.Image}} app_container={{.Id}}'
    docker inspect "$mysql" --format 'mysql_image_id={{.Image}} mysql_container={{.Id}}'
    docker exec "$nginx" nginx -T 2>&1
    cat /tmp/f06-session-isolation.txt
  } > "$artifact/preflight.txt" 2>&1
  set +e
  python3 experiments/cache-fault-tolerance/scripts/cold_cache_probe.py "$artifact" --repeat "$repeat" --concurrency "$concurrency" 2>&1 | tee "$artifact/runner.log"
  result_status=${PIPESTATUS[0]}
  set -e
  printf '%s\n' "$result_status" > "$artifact/runner-exit-code.txt"
  app=$("${base_compose[@]}" ps -q app)
  docker logs --timestamps "$app" > "$artifact/app-container.log" 2>&1 || true
  printf 'finished_at_utc=%s\n' "$(date -u +%FT%T.%NZ)" >> "$artifact/preflight.txt"
  if [[ $result_status -ne 0 ]]; then echo "F06 failed/inconclusive at $artifact; preserving fixture and evidence" >&2; exit "$result_status"; fi
done
echo "F06 cold-cache bursts completed: $artifact_root"
