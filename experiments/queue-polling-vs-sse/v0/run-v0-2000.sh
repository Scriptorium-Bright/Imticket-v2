#!/bin/sh
set -eu

run_number="${1:-}"
case "$run_number" in
  1|2|3) ;;
  *) echo "Usage: $0 {1|2|3}" >&2; exit 2 ;;
esac

reset_code="import urllib.request; request=urllib.request.Request('http://127.0.0.1:8081/_async_probe/stats/reset', method='POST'); urllib.request.urlopen(request, timeout=2).close()"
docker exec imticket-v2-queue python3 -c "$reset_code" >/dev/null
docker exec imticket-v2-queue2 python3 -c "$reset_code" >/dev/null

exec python3 k6/scripts/run-experiment.py baseline \
  --profile musical-high \
  --config experiments/queue-polling-vs-sse/v0/baseline-async-2000.json \
  --workload-model reselection \
  --run-number "$run_number" \
  --accounts k6/fixtures/queue-polling-sse-v0-accounts.local.json
