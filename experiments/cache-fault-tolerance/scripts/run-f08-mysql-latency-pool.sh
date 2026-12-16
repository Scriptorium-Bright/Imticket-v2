#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$repo_dir"
mode=${1:?Usage: run-f08-mysql-latency-pool.sh <OFF|CACHE_ASIDE|WRITE_THROUGH|WRITE_BACK|COALESCING> [repeats] [RR|RC] [concurrency] [delay-ms] [pilot|primary]}
repeats=${2:-3}
isolation=${3:-RC}
concurrency=${4:-64}
delay_ms=${5:-100}
cohort=${6:-primary}
case "$mode" in
  OFF) version=v0 ;;
  CACHE_ASIDE) version=v1 ;;
  WRITE_THROUGH) version=v2 ;;
  WRITE_BACK) version=v3 ;;
  COALESCING) version=v4 ;;
  *) echo "Unsupported seat-cache mode" >&2; exit 2 ;;
esac
case "$isolation" in
  RR) isolation_value=TRANSACTION_REPEATABLE_READ ;;
  RC) isolation_value=TRANSACTION_READ_COMMITTED ;;
  *) echo "Isolation must be RR or RC" >&2; exit 2 ;;
esac
case "$cohort" in pilot|primary) ;; *) echo "Cohort must be pilot or primary" >&2; exit 2 ;; esac
[[ $repeats =~ ^[1-9][0-9]*$ && $concurrency =~ ^[1-9][0-9]*$ && $delay_ms =~ ^[1-9][0-9]*$ ]] || {
  echo "Repeat, concurrency and delay must be positive integers" >&2; exit 2;
}
(( concurrency >= 2 && concurrency <= 200 && delay_ms <= 2000 )) || {
  echo "Concurrency must be 2..200 and delay 1..2000 ms" >&2; exit 2;
}

project=imticket-seat-cache
base_compose=(docker compose -p "$project" -f docker-compose.yml -f docs/seat-cache/lab/compose.override.yml)
cache_compose=("${base_compose[@]}" -f docs/seat-cache/lab/compose.cache.yml)
export PATH="$repo_dir/bin:$PATH"
export SEAT_CACHE_MODE="$mode" SEAT_CACHE_ISOLATION="$isolation_value"
export SEAT_CACHE_APP_TAG=rerun-1000-1500 SEAT_CACHE_BUILD_CONTEXT=source-write-back
export SEAT_CACHE_HTTP_PORT=28080 SEAT_CACHE_PROMETHEUS_PORT=29090
export SEAT_CACHE_TTL=2s SEAT_CACHE_WRITE_BACK_POLL_DELAY=100ms DB_POOL_MAX_SIZE=30 DB_POOL_MIN_IDLE=5 DB_CONNECTION_TIMEOUT_MS=3000
export BASE_URL=http://127.0.0.1:28080
export K6_PROFILES_FILE="$repo_dir/experiments/cache-fault-tolerance/workloads/fault-profile.json"
export PYTHONDONTWRITEBYTECODE=1 QUEUE_ADMISSIONS_PER_SECOND=25 QUEUE_MAX_ACTIVE=200
export QUEUE_HTTP_WORKERS=128 QUEUE_JOIN_RPS=200 SEAT_MAP_RPS=1000 K6_QUEUE_ENABLED=true
unset K6_SSH_TARGET K6_PROMETHEUS_SSH_PORT TEST_ACCESS_TOKEN

if pgrep -af 'run-rerun-1000-1500|run-experiment.py|k6 run' | grep -v "$$" >/dev/null; then
  echo "A performance workload is running; refusing F08 MySQL latency/pool probe" >&2
  exit 2
fi
image="imticket-seat-cache-app:${SEAT_CACHE_APP_TAG}"
if ! docker image inspect "$image" >/dev/null 2>&1; then "${base_compose[@]}" build app queue queue2; fi
"${base_compose[@]}" up -d mysql rabbitmq mailpit redis queue queue2
if [[ $mode == OFF ]]; then
  seat_redis=$("${cache_compose[@]}" ps -q seat-redis)
  if [[ -n $seat_redis ]]; then docker stop "$seat_redis" >/dev/null 2>&1 || true; fi
  "${base_compose[@]}" up -d --force-recreate app nginx prometheus
else
  "${cache_compose[@]}" up -d --force-recreate app nginx prometheus seat-redis
fi
app=$("${base_compose[@]}" ps -q app)
mysql=$("${base_compose[@]}" ps -q mysql)
for target in "$app" "$mysql"; do
  [[ -n $target ]] || { echo "Dedicated app/MySQL service missing" >&2; exit 2; }
  [[ $(docker inspect "$target" --format '{{index .Config.Labels "com.docker.compose.project"}}') == "$project" ]] || {
    echo "Unexpected Compose project container: $target" >&2; exit 2;
  }
done
export K6_DB_CONTAINER="$mysql"
ready=false
for _ in $(seq 1 120); do
  if curl --silent --show-error --fail "$BASE_URL/actuator/health" >/dev/null 2>&1; then ready=true; break; fi
  sleep 2
done
[[ $ready == true ]] || { "${base_compose[@]}" logs --tail=120 app mysql; exit 1; }

expected=REPEATABLE-READ
[[ $isolation == RC ]] && expected=READ-COMMITTED
docker exec "$mysql" sh -ec 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -u root -N -e "SELECT COUNT(*), COALESCE(GROUP_CONCAT(DISTINCT v.VARIABLE_VALUE ORDER BY v.VARIABLE_VALUE), \"none\") FROM performance_schema.threads t JOIN performance_schema.variables_by_thread v ON v.THREAD_ID=t.THREAD_ID WHERE t.PROCESSLIST_USER=\"imticket\" AND v.VARIABLE_NAME=\"transaction_isolation\";"' > /tmp/f08-db-latency-isolation.txt
grep -Fq "$expected" /tmp/f08-db-latency-isolation.txt || { echo "App sessions do not confirm $expected" >&2; exit 1; }
jobs=$(docker exec "$mysql" sh -ec 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -u root -N imticket -e "SELECT COUNT(*) FROM seat_projection_job;"')
[[ $jobs == 0 ]] || { echo "Projection queue must be empty before F08; found $jobs" >&2; exit 2; }
host_veth=$(python3 -c 'import sys;sys.path.insert(0,"experiments/cache-fault-tolerance/scripts");from mysql_latency_pool_probe import mysql_endpoint_veth;print(mysql_endpoint_veth(sys.argv[1])["host_veth"])' "$mysql")
tc_state=$(sudo -n tc qdisc show dev "$host_veth")
[[ "$tc_state" == *noqueue* && "$tc_state" != *netem* ]] || {
  echo "Refusing MySQL latency injection; unexpected existing qdisc on $host_veth: $tc_state" >&2; exit 2;
}

artifact_root="$repo_dir/experiments/cache-fault-tolerance/raw-results/f08-mysql-latency-pool/$cohort/$version/$isolation/delay-${delay_ms}ms"
mkdir -p "$artifact_root"
chmod 700 "$artifact_root"
umask 077
for repeat in $(seq 1 "$repeats"); do
  artifact="$artifact_root/$(date -u +%Y%m%dT%H%M%SZ)-run-$repeat"
  mkdir -m 700 "$artifact"
  {
    printf 'started_at_utc=%s\nmode=%s\nversion=%s\nisolation=%s\nrepeat=%s\nconcurrency=%s\ndelay_ms=%s\nhost_veth=%s\n' \
      "$(date -u +%FT%T.%NZ)" "$mode" "$version" "$isolation" "$repeat" "$concurrency" "$delay_ms" "$host_veth"
    "${base_compose[@]}" ps
    docker inspect "$app" --format 'app_image_id={{.Image}} app_container={{.Id}}'
    docker inspect "$mysql" --format 'mysql_image_id={{.Image}} mysql_container={{.Id}}'
    docker network inspect imticket-seat-cache_default
    sudo -n tc qdisc show dev "$host_veth"
    cat /tmp/f08-db-latency-isolation.txt
  } > "$artifact/preflight.txt" 2>&1
  set +e
  python3 experiments/cache-fault-tolerance/scripts/mysql_latency_pool_probe.py "$artifact" \
    --repeat "$repeat" --concurrency "$concurrency" --delay-ms "$delay_ms" 2>&1 | tee "$artifact/runner.log"
  status=${PIPESTATUS[0]}
  set -e
  printf '%s\n' "$status" > "$artifact/runner-exit-code.txt"
  remaining=$(sudo -n tc qdisc show dev "$host_veth")
  if [[ "$remaining" == *netem* ]]; then
    actual_delay=$(python3 -c 'import sys;sys.path.insert(0,"experiments/cache-fault-tolerance/scripts");from mysql_latency_pool_probe import qdisc_delay_ms;print(qdisc_delay_ms(sys.stdin.read()) or "")' <<< "$remaining")
    delay_matches=$(python3 -c 'import sys;observed=float(sys.argv[1]) if sys.argv[1] else None;expected=float(sys.argv[2]);print(str(observed is not None and abs(observed-expected)<=0.001).lower())' "$actual_delay" "$delay_ms")
    if [[ "$delay_matches" == true ]]; then
      sudo -n tc qdisc del dev "$host_veth" root || true
    else
      printf 'expected_delay_ms=%s\nobserved_delay_ms=%s\nqdisc=%s\n' \
        "$delay_ms" "$actual_delay" "$remaining" > "$artifact/tc-unexpected-state.txt"
    fi
  fi
  restored=$(sudo -n tc qdisc show dev "$host_veth")
  printf '%s\n' "$restored" > "$artifact/tc-final-state.txt"
  app=$("${base_compose[@]}" ps -q app)
  docker logs --timestamps "$app" > "$artifact/app-container.log" 2>&1 || true
  printf 'finished_at_utc=%s\n' "$(date -u +%FT%T.%NZ)" >> "$artifact/preflight.txt"
  if [[ $status -ne 0 || "$restored" != *noqueue* || "$restored" == *netem* ]]; then
    echo "F08 MySQL latency/pool probe failed or qdisc was not restored at $artifact" >&2
    exit 1
  fi
done
echo "F08 MySQL latency/pool probes completed: $artifact_root"
