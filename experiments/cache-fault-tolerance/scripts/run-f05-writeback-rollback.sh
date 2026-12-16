#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$repo_dir"
mode=${1:?Usage: run-f05-writeback-rollback.sh <WRITE_BACK|COALESCING> [repeats]}
repeats=${2:-3}
case "$mode" in WRITE_BACK) version=v3 ;; COALESCING) version=v4 ;; *) echo "F05 applies to WRITE_BACK or COALESCING" >&2; exit 2 ;; esac
[[ $repeats =~ ^[1-9][0-9]*$ ]] || { echo "Repeat count must be positive" >&2; exit 2; }

project=imticket-seat-cache
base_compose=(docker compose -p "$project" -f docker-compose.yml -f docs/seat-cache/lab/compose.override.yml)
compose=("${base_compose[@]}" -f docs/seat-cache/lab/compose.cache.yml)
export PATH="$repo_dir/bin:$PATH"
export SEAT_CACHE_MODE="$mode" SEAT_CACHE_ISOLATION=TRANSACTION_READ_COMMITTED
export SEAT_CACHE_APP_TAG=rerun-1000-1500 SEAT_CACHE_BUILD_CONTEXT=source-write-back
export SEAT_CACHE_HTTP_PORT=28080 SEAT_CACHE_PROMETHEUS_PORT=29090
export SEAT_CACHE_TTL=2s SEAT_CACHE_WRITE_BACK_POLL_DELAY=10m DB_POOL_MAX_SIZE=30
export BASE_URL=http://127.0.0.1:28080
export K6_PROFILES_FILE="$repo_dir/experiments/cache-fault-tolerance/workloads/fault-profile.json"
export PYTHONDONTWRITEBYTECODE=1 QUEUE_ADMISSIONS_PER_SECOND=25 QUEUE_MAX_ACTIVE=200
export QUEUE_HTTP_WORKERS=128 QUEUE_JOIN_RPS=200 SEAT_MAP_RPS=25 K6_QUEUE_ENABLED=true
unset K6_SSH_TARGET K6_PROMETHEUS_SSH_PORT TEST_ACCESS_TOKEN

if pgrep -af 'run-rerun-1000-1500|run-experiment.py|k6 run' | grep -v "$$" >/dev/null; then echo "A performance workload is running; refusing F05" >&2; exit 2; fi
image="imticket-seat-cache-app:${SEAT_CACHE_APP_TAG}"
if ! docker image inspect "$image" >/dev/null 2>&1; then "${compose[@]}" build app queue queue2; fi
"${compose[@]}" up -d mysql rabbitmq mailpit redis queue queue2
"${compose[@]}" up -d --force-recreate app nginx seat-redis
mysql=$("${compose[@]}" ps -q mysql)
app=$("${compose[@]}" ps -q app)
for target in "$mysql" "$app"; do
  [[ -n $target ]] || { echo "Dedicated lab container missing" >&2; exit 2; }
  [[ $(docker inspect "$target" --format '{{index .Config.Labels "com.docker.compose.project"}}') == "$project" ]] || { echo "Unexpected Compose project label: $target" >&2; exit 2; }
done
export K6_DB_CONTAINER="$mysql"
ready=false
for _ in $(seq 1 120); do if curl --silent --show-error --fail "$BASE_URL/actuator/health" >/dev/null 2>&1; then ready=true; break; fi; sleep 2; done
[[ $ready == true ]] || { "${compose[@]}" logs --tail=120 app mysql; exit 1; }

artifact_root="$repo_dir/experiments/cache-fault-tolerance/raw-results/f05-writeback-rollback/$version/RC"
mkdir -p "$artifact_root"; umask 077
for repeat in $(seq 1 "$repeats"); do
  artifact="$artifact_root/$(date -u +%Y%m%dT%H%M%SZ)-run-$repeat"; mkdir -m 700 "$artifact"
  credentials_cleanup() { rm -f "$artifact"/tokens-*.local.json "$artifact/recovery-accounts.local.json" "$artifact/recovery-accounts.local.json.lock"; }
  trigger_cleanup() { python3 experiments/cache-fault-tolerance/scripts/writeback_job_rollback_probe.py release "$artifact" >/dev/null 2>&1 || true; }
  trap 'trigger_cleanup; credentials_cleanup' EXIT
  export SEAT_CACHE_WRITE_BACK_POLL_DELAY=10m
  "${compose[@]}" up -d --no-deps --force-recreate app nginx > "$artifact/app-poll-paused.log" 2>&1
  ready=false
  for _ in $(seq 1 60); do if curl --silent --show-error --fail "$BASE_URL/actuator/health" >/dev/null 2>&1; then ready=true; break; fi; sleep 2; done
  [[ $ready == true ]] || { "${compose[@]}" logs --tail=120 app > "$artifact/start-failure.log" 2>&1; exit 1; }
  app=$("${compose[@]}" ps -q app)
  { printf 'mode=%s\nisolation=RC\nrepeat=%s\nworker_poll_delay=10m during staging\n' "$mode" "$repeat"; "${compose[@]}" ps; docker inspect "$app" --format 'app_image={{.Image}} container={{.Id}}'; docker exec "$mysql" sh -ec 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -u root -e "SELECT @@version, @@global.transaction_isolation, @@innodb_flush_log_at_trx_commit, @@sync_binlog;"'; } > "$artifact/preflight.txt" 2>&1
  jobs=$(docker exec "$mysql" sh -ec 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -u root -N imticket -e "SELECT COUNT(*) FROM seat_projection_job;"')
  [[ $jobs == 0 ]] || { echo "Projection queue must be empty; found $jobs" >&2; exit 2; }
  python3 docs/seat-cache/lab/recovery_probe.py stage "$artifact/recovery.json" > "$artifact/stage.log" 2>&1
  python3 experiments/cache-fault-tolerance/scripts/writeback_job_rollback_probe.py inject "$artifact"
  printf 'failure_trigger_created_at=%s\n' "$(date -u +%FT%T.%NZ)" > "$artifact/fault-timestamps.txt"
  export SEAT_CACHE_WRITE_BACK_POLL_DELAY=100ms
  "${compose[@]}" up -d --no-deps --force-recreate app nginx > "$artifact/app-worker-enabled.log" 2>&1
  ready=false
  for _ in $(seq 1 60); do if curl --silent --show-error --fail "$BASE_URL/actuator/health" >/dev/null 2>&1; then ready=true; break; fi; sleep 2; done
  [[ $ready == true ]] || { "${compose[@]}" logs --tail=120 app > "$artifact/restart-failure.log" 2>&1; exit 1; }
  sleep 4
  python3 experiments/cache-fault-tolerance/scripts/writeback_job_rollback_probe.py assert-rollback "$artifact"
  printf 'failure_trigger_removed_at=%s\n' "$(date -u +%FT%T.%NZ)" >> "$artifact/fault-timestamps.txt"
  python3 experiments/cache-fault-tolerance/scripts/writeback_job_rollback_probe.py release "$artifact"
  verified=false
  for _ in $(seq 1 60); do
    if python3 docs/seat-cache/lab/recovery_probe.py observe "$artifact/recovery.json" > "$artifact/observe.log" 2>&1; then verified=true; break; fi
    sleep 1
  done
  [[ $verified == true ]] || { echo "Projection did not converge after trigger removal; preserving fixture $artifact" >&2; exit 1; }
  python3 experiments/cache-fault-tolerance/scripts/writeback_job_rollback_probe.py verify "$artifact"
  python3 docs/seat-cache/lab/recovery_probe.py clean "$artifact/recovery.json" > "$artifact/cleanup.log" 2>&1
  credentials_cleanup
  trap - EXIT
  printf 'finished_at_utc=%s\n' "$(date -u +%FT%T.%NZ)" >> "$artifact/preflight.txt"
done
echo "F05 rollback probe completed: $artifact_root"
