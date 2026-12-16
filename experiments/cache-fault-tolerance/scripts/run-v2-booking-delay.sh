#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$repo_dir"
[[ $# -eq 3 ]] || {
  echo "Usage: run-v2-booking-delay.sh <repeats> <RC|RR> <delay-ms>" >&2
  exit 2
}
repeats=$1
isolation=$2
delay_ms=$3

[[ $repeats =~ ^[1-9][0-9]*$ && $delay_ms =~ ^[1-9][0-9]*$ ]] || {
  echo "Usage: run-v2-booking-delay.sh <repeats> <RC|RR> <delay-ms>" >&2
  exit 2
}
(( delay_ms <= 2000 )) || { echo "Delay must be at most 2000ms" >&2; exit 2; }
case "$isolation" in
  RC) isolation_value=TRANSACTION_READ_COMMITTED ;;
  RR) isolation_value=TRANSACTION_REPEATABLE_READ ;;
  *) echo "Isolation must be RC or RR" >&2; exit 2 ;;
esac

project=imticket-seat-cache
base_compose() {
  docker compose -p "$project" -f docker-compose.yml -f docs/seat-cache/lab/compose.override.yml "$@"
}
cache_compose() {
  docker compose -p "$project" -f docker-compose.yml -f docs/seat-cache/lab/compose.override.yml \
    -f docs/seat-cache/lab/compose.cache.yml "$@"
}

export PATH="$repo_dir/bin:$PATH"
export SEAT_CACHE_MODE=WRITE_THROUGH SEAT_CACHE_ISOLATION="$isolation_value"
export SEAT_CACHE_APP_TAG=rerun-1000-1500 SEAT_CACHE_BUILD_CONTEXT=source-write-back
export SEAT_CACHE_HTTP_PORT=28080 SEAT_CACHE_PROMETHEUS_PORT=29090
export SEAT_CACHE_TTL=2s SEAT_CACHE_WRITE_BACK_POLL_DELAY=100ms
export DB_POOL_MAX_SIZE=30 DB_POOL_MIN_IDLE=5 DB_CONNECTION_TIMEOUT_MS=3000
export BASE_URL=http://127.0.0.1:28080
export K6_QUEUE_ENABLED=true PYTHONDONTWRITEBYTECODE=1
export QUEUE_ADMISSIONS_PER_SECOND=25 QUEUE_MAX_ACTIVE=200
export QUEUE_HTTP_WORKERS=128 QUEUE_JOIN_RPS=200 SEAT_MAP_RPS=25
unset K6_SSH_TARGET K6_PROMETHEUS_SSH_PORT TEST_ACCESS_TOKEN TEST_TOKENS_FILE

if pgrep -af 'run-rerun-1000-1500|run-experiment.py|k6 run' | grep -v "$$" >/dev/null; then
  echo "A performance workload is running; refusing V2 booking-delay probe" >&2
  exit 2
fi
existing=$(base_compose ps -aq)
if [[ -n $existing ]]; then
  echo "Dedicated Compose project already has containers; refusing to replace them" >&2
  exit 2
fi

image="imticket-seat-cache-app:$SEAT_CACHE_APP_TAG"
if ! docker image inspect "$image" >/dev/null 2>&1; then
  base_compose build app queue queue2
fi

cleanup_project() {
  cache_compose down --remove-orphans >/dev/null 2>&1 || true
}
trap cleanup_project EXIT

base_compose up -d mysql rabbitmq mailpit redis queue queue2
cache_compose up -d --force-recreate app nginx prometheus seat-redis

mysql=$(base_compose ps -q mysql)
app=$(base_compose ps -q app)
for target in "$mysql" "$app"; do
  [[ -n $target ]] || { echo "Dedicated app/MySQL container missing" >&2; exit 2; }
  [[ $(docker inspect "$target" --format '{{index .Config.Labels "com.docker.compose.project"}}') == "$project" ]] || {
    echo "Unexpected Compose project container: $target" >&2
    exit 2
  }
done
export K6_DB_CONTAINER="$mysql"

ready=false
for _ in $(seq 1 120); do
  if curl --silent --show-error --fail "$BASE_URL/actuator/health" >/dev/null 2>&1; then
    ready=true
    break
  fi
  sleep 2
done
[[ $ready == true ]] || { base_compose logs --tail=120 app mysql; exit 1; }

expected=READ-COMMITTED
[[ $isolation == RR ]] && expected=REPEATABLE-READ
docker exec "$mysql" sh -ec 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -u root -N -e "SELECT COUNT(*), COALESCE(GROUP_CONCAT(DISTINCT v.VARIABLE_VALUE ORDER BY v.VARIABLE_VALUE), \"none\") FROM performance_schema.threads t JOIN performance_schema.variables_by_thread v ON v.THREAD_ID=t.THREAD_ID WHERE t.PROCESSLIST_USER=\"imticket\" AND v.VARIABLE_NAME=\"transaction_isolation\";"' > /tmp/v2-booking-delay-isolation.txt
grep -Fq "$expected" /tmp/v2-booking-delay-isolation.txt || {
  echo "App DB sessions do not confirm $expected" >&2
  exit 1
}

artifact_root="$repo_dir/experiments/cache-fault-tolerance/raw-results/v2-booking-write-delay/v2/$isolation/delay-"$delay_ms"ms"
mkdir -p "$artifact_root"
chmod 700 "$artifact_root"
umask 077
for repeat in $(seq 1 "$repeats"); do
  artifact="$artifact_root/$(date -u +%Y%m%dT%H%M%SZ)-run-$repeat"
  mkdir -m 700 "$artifact"
  {
    printf 'started_at_utc=%s\nmode=WRITE_THROUGH\nisolation=%s\nrepeat=%s\ndelay_ms=%s\n' \
      "$(date -u +%FT%T.%NZ)" "$isolation" "$repeat" "$delay_ms"
    cache_compose ps
    docker inspect "$app" --format 'app_image_id={{.Image}} app_container={{.Id}}'
    docker inspect "$mysql" --format 'mysql_image_id={{.Image}} mysql_container={{.Id}}'
    docker network inspect imticket-seat-cache_default
    cat /tmp/v2-booking-delay-isolation.txt
  } > "$artifact/preflight.txt" 2>&1
  set +e
  python3 experiments/cache-fault-tolerance/scripts/v2_booking_delay_probe.py "$artifact" \
    --repeat "$repeat" --delay-ms "$delay_ms" > "$artifact/runner.log" 2>&1
  status=$?
  set -e
  cat "$artifact/runner.log"
  printf '%s\n' "$status" > "$artifact/runner-exit-code.txt"
  current=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["mysql_network_endpoint"]["host_veth"])' \
    "$artifact/result.json" 2>/dev/null || true)
  if [[ -n $current ]]; then
    qdisc=$(sudo -n tc qdisc show dev "$current" 2>&1 || true)
    expected_delay="delay "$delay_ms"ms"
    if [[ "$qdisc" == *"$expected_delay"* ]]; then
      sudo -n tc qdisc del dev "$current" root || true
    fi
    sudo -n tc qdisc show dev "$current" > "$artifact/tc-final-state.txt" 2>&1 || true
  fi
  if [[ $status -ne 0 ]]; then
    echo "V2 booking-delay safety/reconciliation failed at $artifact" >&2
    exit "$status"
  fi
done

echo "V2 booking-write delay probe completed: $artifact_root"
