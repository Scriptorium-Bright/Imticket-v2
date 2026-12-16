#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$repo_dir"

mode=${1:?Usage: run-rerun-1000-1500.sh <OFF|CACHE_ASIDE|WRITE_THROUGH|WRITE_BACK|COALESCING> <RR|RC> [journey-smoke|baseline] [repeats]}
isolation=${2:?Choose RR or RC}
kind=${3:-baseline}
repeats=${4:-3}

case "$mode" in
  OFF|CACHE_ASIDE|WRITE_THROUGH|WRITE_BACK|COALESCING) ;;
  *) echo "Unsupported seat cache mode: $mode" >&2; exit 2 ;;
esac
case "$isolation" in
  RR) isolation_value=TRANSACTION_REPEATABLE_READ ;;
  RC) isolation_value=TRANSACTION_READ_COMMITTED ;;
  *) echo "Isolation must be RR or RC" >&2; exit 2 ;;
esac
case "$kind" in
  journey-smoke) repeats=1 ;;
  baseline) ;;
  *) echo "Kind must be journey-smoke or baseline" >&2; exit 2 ;;
esac
if [[ ! $repeats =~ ^[1-9][0-9]*$ ]]; then
  echo "Repeat count must be a positive integer" >&2
  exit 2
fi

project=imticket-seat-cache
base_compose=(docker compose -p "$project" -f docker-compose.yml -f docs/seat-cache/lab/compose.override.yml)
cache_compose=("${base_compose[@]}" -f docs/seat-cache/lab/compose.cache.yml)

export PATH="$repo_dir/bin:$PATH"
export SEAT_CACHE_MODE="$mode"
export SEAT_CACHE_ISOLATION="$isolation_value"
export SEAT_CACHE_APP_TAG=rerun-1000-1500
export SEAT_CACHE_BUILD_CONTEXT=source-write-back
export SEAT_CACHE_HTTP_PORT=28080
export SEAT_CACHE_PROMETHEUS_PORT=29090
export SEAT_CACHE_TTL=2s
export SEAT_CACHE_WRITE_BACK_POLL_DELAY=100ms
export QUEUE_ADMISSIONS_PER_SECOND=25
export QUEUE_MAX_ACTIVE=200
export QUEUE_HTTP_WORKERS=128
export QUEUE_JOIN_RPS=200
export SEAT_MAP_RPS=25
export DB_POOL_MAX_SIZE=30
export PYTHONDONTWRITEBYTECODE=1

image="imticket-seat-cache-app:${SEAT_CACHE_APP_TAG}"
if ! docker image inspect "$image" >/dev/null 2>&1; then
  "${base_compose[@]}" build app
fi

# Start only the dedicated project's dependencies. No other Compose project is addressed.
"${base_compose[@]}" up -d mysql rabbitmq mailpit redis queue queue2
if [[ $mode == OFF ]]; then
  seat_redis=$("${cache_compose[@]}" ps -q seat-redis)
  if [[ -n $seat_redis ]]; then docker stop "$seat_redis" >/dev/null; fi
  "${base_compose[@]}" up -d --force-recreate app nginx prometheus
else
  "${cache_compose[@]}" up -d --force-recreate app nginx prometheus seat-redis
fi

base_url="http://127.0.0.1:${SEAT_CACHE_HTTP_PORT}"
ready=false
for _ in $(seq 1 120); do
  if curl --silent --show-error --fail "$base_url/actuator/health" >/dev/null 2>&1; then
    ready=true
    break
  fi
  sleep 2
done
if [[ $ready != true ]]; then
  "${base_compose[@]}" ps
  "${base_compose[@]}" logs --tail=120 app nginx
  exit 1
fi

mysql=$("${base_compose[@]}" ps -q mysql)
redis=$("${base_compose[@]}" ps -q redis)
app=$("${base_compose[@]}" ps -q app)
if [[ -z $mysql || -z $redis || -z $app ]]; then
  echo "Dedicated MySQL, queue Redis, or app container is missing" >&2
  exit 1
fi

# Reset only the dedicated queue Redis and, when applicable, seat Redis between cache cells.
docker exec "$redis" redis-cli FLUSHDB >/dev/null
if [[ $mode != OFF ]]; then
  seat_redis=$("${cache_compose[@]}" ps -q seat-redis)
  if [[ -z $seat_redis ]]; then echo "Dedicated seat Redis is missing" >&2; exit 1; fi
  docker exec "$seat_redis" redis-cli FLUSHDB >/dev/null
fi

observation_root="$repo_dir/seat-cache-observations"
mkdir -p "$observation_root"
cell_dir="$observation_root/$(date -u +%Y%m%dT%H%M%S%NZ)-rerun-${mode}-${isolation}-${kind}"
mkdir -m 700 "$cell_dir"
cat > "$cell_dir/experiment-settings.txt" <<EOF
project=$project
image=$image
seat_cache_mode=$mode
isolation=$isolation_value
seat_count=1000
target_users=1500
queue_admissions_per_second=25
queue_max_active=200
queue_join_rps=200
seat_map_rps=25
queue_http_workers=128
seat_cache_ttl=$SEAT_CACHE_TTL
seat_cache_write_back_poll_delay=$SEAT_CACHE_WRITE_BACK_POLL_DELAY
workload_model=reselection
repeats=$repeats
EOF

docker inspect "$app" --format '{{range .Config.Env}}{{println .}}{{end}}' \
  | grep -E '^(SEAT_CACHE_MODE|SPRING_DATASOURCE_HIKARI_TRANSACTION_ISOLATION|SEAT_CACHE_TTL|SEAT_CACHE_WRITE_BACK_POLL_DELAY)=' \
  > "$cell_dir/app-experiment-env.txt" || true
docker exec -i "$mysql" sh -ec 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -u root -N imticket' \
  > "$cell_dir/app-session-isolation.tsv" <<'SQL'
SELECT COUNT(*), COALESCE(GROUP_CONCAT(DISTINCT v.VARIABLE_VALUE ORDER BY v.VARIABLE_VALUE), 'none')
FROM performance_schema.threads t
JOIN performance_schema.variables_by_thread v ON v.THREAD_ID = t.THREAD_ID
WHERE t.PROCESSLIST_USER = 'imticket' AND v.VARIABLE_NAME = 'transaction_isolation';
SQL
expected_isolation=REPEATABLE-READ
if [[ $isolation == RC ]]; then expected_isolation=READ-COMMITTED; fi
if ! grep -Fq "$expected_isolation" "$cell_dir/app-session-isolation.tsv"; then
  echo "App DB sessions did not confirm $expected_isolation; see $cell_dir/app-session-isolation.tsv" >&2
  exit 1
fi

if [[ $kind == journey-smoke ]]; then
  bash docs/seat-cache/lab/run-v0.sh journey-smoke 1 1 docs/seat-cache/lab/rerun-1000-1500.json \
    2>&1 | tee "$cell_dir/runner.log"
else
  bash docs/seat-cache/lab/run-v0.sh baseline "$repeats" 1 docs/seat-cache/lab/rerun-1000-1500.json \
    2>&1 | tee "$cell_dir/runner.log"
fi
