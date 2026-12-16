#!/usr/bin/env bash
set -euo pipefail

# Repeat the existing V4/RR workload and retain the app exception log that was
# missing from the original performance run artifacts. Run only on the OCI lab.
repo_dir=${1:-/home/ubuntu/imticket-seat-cache-lab}
cd "$repo_dir"

project=imticket-seat-cache
compose=(docker compose -p "$project" -f docker-compose.yml \
  -f docs/seat-cache/lab/compose.override.yml \
  -f docs/seat-cache/lab/compose.cache.yml)

if [[ $("${compose[@]}" ps --services --filter status=running | wc -l | tr -d ' ') -lt 1 ]]; then
  echo "Dedicated Compose project is not running" >&2
  exit 2
fi
app=$("${compose[@]}" ps -q app)
if [[ -z $app || $(docker inspect "$app" --format '{{index .Config.Labels "com.docker.compose.project"}}') != "$project" ]]; then
  echo "Refusing to run without the expected app container/project label" >&2
  exit 2
fi

run_id=$(date -u +%Y%m%dT%H%M%SZ)
artifact="$PWD/experiments/cache-fault-tolerance/raw-results/v4-rr-diagnostic/$run_id"
mkdir -p "$artifact"
umask 077

{
  printf 'started_at_utc=%s\n' "$(date -u +%FT%T.%NZ)"
  printf 'project=%s\napp_container=%s\n' "$project" "$app"
  docker inspect "$app" --format 'app_image={{.Image}} app_created={{.Created}}'
  docker ps --filter "label=com.docker.compose.project=$project" \
    --format 'container={{.ID}} name={{.Names}} image={{.Image}} status={{.Status}}'
} > "$artifact/preflight.txt"

runner_status=0
for repeat in 1 2 3; do
  set +e
  bash docs/seat-cache/lab/run-rerun-1000-1500.sh COALESCING RR baseline 1 \
    2>&1 | tee "$artifact/runner-run-$repeat.log"
  this_status=${PIPESTATUS[0]}
  set -e
  runner_status=$((runner_status + this_status))

  # run-rerun recreates the app before each repetition, so resolve and save
  # the current container immediately after that repetition exits.
  app=$("${compose[@]}" ps -q app)
  if [[ -z $app || $(docker inspect "$app" --format '{{index .Config.Labels "com.docker.compose.project"}}') != "$project" ]]; then
    echo "Could not resolve the expected app after repetition $repeat" >&2
    runner_status=$((runner_status + 2))
    continue
  fi
  docker logs --timestamps "$app" > "$artifact/app-container-run-$repeat.log" 2>&1 || true
  grep -n -E -B4 -A16 \
    'Unexpected error|scheduled task|Lock wait timeout|Deadlock found|TransactionSystemException|PessimisticLock|LockAcquisition|seat\.write\.back|ERROR' \
    "$artifact/app-container-run-$repeat.log" > "$artifact/app-exceptions-run-$repeat.log" || true
done

printf '%s\n' "$runner_status" > "$artifact/runner-exit-code.txt"
printf 'finished_at_utc=%s\n' "$(date -u +%FT%T.%NZ)" >> "$artifact/preflight.txt"
printf 'artifact=%s\nrunner_exit_code=%s\n' "$artifact" "$runner_status"
exit "$runner_status"
