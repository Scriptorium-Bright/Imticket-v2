#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$repo_dir"
mode=${1:?Usage: run-f13-redis-eviction.sh <CACHE_ASIDE|WRITE_THROUGH|WRITE_BACK|COALESCING> <allkeys-lru|noeviction> [repeats]}
policy=${2:?Policy is required}
repeats=${3:-3}
case "$mode" in
  CACHE_ASIDE) version=v1 ;;
  WRITE_THROUGH) version=v2 ;;
  WRITE_BACK) version=v3 ;;
  COALESCING) version=v4 ;;
  *) echo "F13 requires a seat-cache mode" >&2; exit 2 ;;
esac
case "$policy" in allkeys-lru|noeviction) ;; *) echo "Unsupported Redis policy" >&2; exit 2 ;; esac
[[ $repeats =~ ^[1-9][0-9]*$ ]] || { echo "Repeat count must be positive" >&2; exit 2; }

project=imticket-seat-cache
compose=(docker compose -p "$project" -f docker-compose.yml -f docs/seat-cache/lab/compose.override.yml -f docs/seat-cache/lab/compose.cache.yml)
export PATH="$repo_dir/bin:$PATH"
export SEAT_CACHE_MODE="$mode" SEAT_CACHE_ISOLATION=TRANSACTION_READ_COMMITTED
export SEAT_CACHE_APP_TAG=rerun-1000-1500 SEAT_CACHE_BUILD_CONTEXT=source-write-back
export SEAT_CACHE_HTTP_PORT=28080 SEAT_CACHE_PROMETHEUS_PORT=29090
export SEAT_CACHE_TTL=2s SEAT_CACHE_WRITE_BACK_POLL_DELAY=100ms DB_POOL_MAX_SIZE=30
export BASE_URL=http://127.0.0.1:28080 F13_POLICY="$policy"
export K6_PROFILES_FILE="$repo_dir/experiments/cache-fault-tolerance/workloads/fault-profile.json"
export PYTHONDONTWRITEBYTECODE=1 QUEUE_ADMISSIONS_PER_SECOND=25 QUEUE_MAX_ACTIVE=200
export QUEUE_HTTP_WORKERS=128 QUEUE_JOIN_RPS=200 SEAT_MAP_RPS=25 K6_QUEUE_ENABLED=true
unset K6_SSH_TARGET K6_PROMETHEUS_SSH_PORT TEST_ACCESS_TOKEN

if pgrep -af 'run-rerun-1000-1500|run-experiment.py|k6 run' | grep -v "$$" >/dev/null; then
  echo "A performance workload is running; refusing F13" >&2
  exit 2
fi
image="imticket-seat-cache-app:${SEAT_CACHE_APP_TAG}"
if ! docker image inspect "$image" >/dev/null 2>&1; then "${compose[@]}" build app queue queue2; fi
"${compose[@]}" up -d mysql rabbitmq mailpit redis queue queue2
"${compose[@]}" up -d --force-recreate app nginx prometheus seat-redis
mysql=$("${compose[@]}" ps -q mysql)
app=$("${compose[@]}" ps -q app)
seat_redis=$("${compose[@]}" ps -q seat-redis)
for target in "$mysql" "$app" "$seat_redis"; do
  [[ -n $target ]] || { echo "Dedicated lab service missing" >&2; exit 2; }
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
[[ $ready == true ]] || { "${compose[@]}" logs --tail=120 app mysql seat-redis; exit 1; }

docker exec "$mysql" sh -ec 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -u root -N -e "SELECT COUNT(*), COALESCE(GROUP_CONCAT(DISTINCT v.VARIABLE_VALUE ORDER BY v.VARIABLE_VALUE), \"none\") FROM performance_schema.threads t JOIN performance_schema.variables_by_thread v ON v.THREAD_ID=t.THREAD_ID WHERE t.PROCESSLIST_USER=\"imticket\" AND v.VARIABLE_NAME=\"transaction_isolation\";"' > /tmp/f13-session-isolation.txt
grep -Fq "READ-COMMITTED" /tmp/f13-session-isolation.txt || { echo "App DB sessions do not confirm READ-COMMITTED" >&2; exit 1; }
jobs=$(docker exec "$mysql" sh -ec 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -u root -N imticket -e "SELECT COUNT(*) FROM seat_projection_job;"')
[[ $jobs == 0 ]] || { echo "Projection queue must be empty before F13; found $jobs" >&2; exit 2; }

artifact_root="$repo_dir/experiments/cache-fault-tolerance/raw-results/f13-seat-redis-eviction/$policy/$version/RC"
mkdir -p "$artifact_root"
chmod 700 "$artifact_root"
umask 077
for repeat in $(seq 1 "$repeats"); do
  artifact="$artifact_root/$(date -u +%Y%m%dT%H%M%SZ)-run-$repeat"
  mkdir -m 700 "$artifact"
  {
    printf 'started_at_utc=%s\nmode=%s\nversion=%s\npolicy=%s\nisolation=RC\nrepeat=%s\n' \
      "$(date -u +%FT%T.%NZ)" "$mode" "$version" "$policy" "$repeat"
    "${compose[@]}" ps
    docker inspect "$app" --format 'app_image_id={{.Image}} app_container={{.Id}}'
    docker inspect "$seat_redis" --format 'seat_redis_image_id={{.Image}} container={{.Id}}'
    cat /tmp/f13-session-isolation.txt
  } > "$artifact/preflight.txt" 2>&1
  set +e
  python3 experiments/cache-fault-tolerance/scripts/redis_eviction_probe.py "$artifact" --repeat "$repeat" 2>&1 | tee "$artifact/runner.log"
  status=${PIPESTATUS[0]}
  set -e
  printf '%s\n' "$status" > "$artifact/runner-exit-code.txt"
  docker logs --timestamps "$app" > "$artifact/app-container.log" 2>&1 || true
  printf 'finished_at_utc=%s\n' "$(date -u +%FT%T.%NZ)" >> "$artifact/preflight.txt"
  if [[ $status -ne 0 ]]; then
    echo "F13 failed/inconclusive at $artifact; preserve fault state and evidence" >&2
    exit "$status"
  fi
done
echo "F13 Redis pressure completed: $artifact_root"

