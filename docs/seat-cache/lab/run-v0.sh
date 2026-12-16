#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../../.."
repo_dir=$PWD
project=imticket-seat-cache
compose=(docker compose -p "$project" -f docker-compose.yml -f docs/seat-cache/lab/compose.override.yml)
if [[ ${SEAT_CACHE_MODE:-OFF} != OFF ]]; then
  compose+=(-f docs/seat-cache/lab/compose.cache.yml)
fi

mode=${1:-journey-smoke}
repeats=${2:-1}
performances=${3:-1}
config=${4:-docs/seat-cache/lab/v0-comparison.json}
case "$mode" in
  journey-smoke|baseline) ;;
  *) echo 'Usage: bash docs/seat-cache/lab/run-v0.sh [journey-smoke|baseline] [repeats] [performances] [config]' >&2; exit 2 ;;
esac
if [[ ! $repeats =~ ^[1-9][0-9]*$ ]] || [[ $mode == journey-smoke && $repeats != 1 ]]; then
  echo 'Repeat count must be positive and smoke only supports one run' >&2
  exit 2
fi

export PATH="$repo_dir/bin:$PATH"
http_binding="127.0.0.1:${SEAT_CACHE_HTTP_PORT:-28080}"
prometheus_binding="127.0.0.1:${SEAT_CACHE_PROMETHEUS_PORT:-29090}"
if [[ $("${compose[@]}" port nginx 80) != "$http_binding" ]] ||
   [[ $("${compose[@]}" port prometheus 9090) != "$prometheus_binding" ]]; then
  echo 'The expected HTTP and monitoring ports must belong to the dedicated seat cache project' >&2
  exit 2
fi
export BASE_URL="http://$http_binding"
export PROMETHEUS_URL="http://$prometheus_binding"
export K6_PROFILES_FILE="$repo_dir/docs/seat-cache/lab/profiles.json"
export PYTHONDONTWRITEBYTECODE=1
unset K6_SSH_TARGET K6_PROMETHEUS_SSH_PORT
export K6_DB_CONTAINER=$("${compose[@]}" ps -q mysql)
redis=$("${compose[@]}" ps -q redis)
seat_redis=""
if [[ ${SEAT_CACHE_MODE:-OFF} != OFF ]]; then
  seat_redis=$("${compose[@]}" ps -q seat-redis)
  if [[ -z $seat_redis ]]; then
    echo 'The cache variant requires the separate seat Redis service' >&2
    exit 2
  fi
fi
if [[ -z $K6_DB_CONTAINER || -z $redis ]]; then
  echo 'Start the dedicated seat cache project before running this script' >&2
  exit 2
fi

umask 077
artifact_dir="$repo_dir/seat-cache-observations/$(date -u +%Y%m%dT%H%M%S%NZ)-$mode"
mkdir -p "$artifact_dir"
printf 'Observation directory: %s\n' "$artifact_dir"

mysql_admin() {
  docker exec -i "$K6_DB_CONTAINER" sh -ec 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -u root -BN imticket'
}

settings_sql="SHOW GLOBAL VARIABLES WHERE Variable_name IN ('version','transaction_isolation','innodb_lock_wait_timeout','innodb_buffer_pool_size','innodb_redo_log_capacity','innodb_log_buffer_size','innodb_flush_log_at_trx_commit','sync_binlog','log_bin','innodb_flush_method');"
printf '%s\n' "$settings_sql" 'SHOW INDEX FROM seat;' | mysql_admin > "$artifact_dir/mysql-settings.tsv"
"${compose[@]}" images > "$artifact_dir/images.txt"
printf '%s\n' "${SEAT_CACHE_MODE:-OFF}" > "$artifact_dir/seat-cache-mode.txt"
docker exec "$redis" redis-cli CONFIG GET appendonly appendfsync save maxmemory maxmemory-policy > "$artifact_dir/redis-settings.txt"
if [[ -n $seat_redis ]]; then
  docker exec "$seat_redis" redis-cli CONFIG GET appendonly appendfsync save maxmemory maxmemory-policy > "$artifact_dir/seat-redis-settings.txt"
fi
k6 version > "$artifact_dir/k6-version.txt"

status_sql="SHOW GLOBAL STATUS WHERE Variable_name IN ('Com_select','Com_update','Com_insert','Innodb_rows_read','Innodb_rows_updated','Innodb_buffer_pool_read_requests','Innodb_buffer_pool_reads','Innodb_buffer_pool_pages_dirty','Innodb_os_log_written','Innodb_data_written','Innodb_row_lock_waits','Innodb_row_lock_time','Innodb_row_lock_current_waits');"
projection_sql="SELECT COUNT(*), COALESCE(TIMESTAMPDIFF(SECOND, MIN(created_at), UTC_TIMESTAMP()), 0) FROM seat_projection_job;"

sample_redis() {
  local stamp=$1 container=$2 target=$3
  docker exec "$container" redis-cli INFO stats memory persistence | awk -v stamp="$stamp" '
    /^(keyspace_hits|keyspace_misses|evicted_keys|instantaneous_ops_per_sec|used_memory|aof_current_size|aof_delayed_fsync):/ {
      sub(/\r$/, ""); print stamp "\t" $0
    }' >> "$target"
}

sample_status() {
  while true; do
    stamp=$(date -u +%FT%T.%NZ)
    printf '%s\n' "$status_sql" | mysql_admin | awk -v stamp="$stamp" '{print stamp "\t" $0}' >> "$artifact_dir/mysql-status.tsv"
    stamp=$(date -u +%FT%T.%NZ)
    sample_redis "$stamp" "$redis" "$artifact_dir/queue-redis.tsv"
    if [[ -n $seat_redis ]]; then
      sample_redis "$stamp" "$seat_redis" "$artifact_dir/seat-redis.tsv"
    fi
    if [[ ${SEAT_CACHE_MODE:-OFF} == WRITE_BACK || ${SEAT_CACHE_MODE:-OFF} == COALESCING ]]; then
      printf '%s\n' "$projection_sql" | mysql_admin | awk -v stamp="$stamp" '{print stamp "\t" $0}' >> "$artifact_dir/seat-projection-pending.tsv"
    fi
    sleep 2
  done
}

sample_status 2>"$artifact_dir/sampler-errors.log" &
sampler_pid=$!
LC_ALL=C TZ=UTC iostat -t -dx -y 1 > "$artifact_dir/iostat.txt" 2>"$artifact_dir/iostat-errors.log" &
iostat_pid=$!
trap 'kill "$sampler_pid" "$iostat_pid" 2>/dev/null || true; wait "$sampler_pid" "$iostat_pid" 2>/dev/null || true' EXIT

python3 k6/scripts/run-experiment.py "$mode" \
  --config "$config" --repeat "$repeats" --performances "$performances" \
  2>&1 | tee "$artifact_dir/runner.log"
