#!/usr/bin/env bash
set -euo pipefail

base=(docker compose -f compose.yml -f compose-confirmation-timing.yml)
split=("${base[@]}" -f compose-isolation.yml)

wait_app() {
    for ((attempt = 0; attempt < 90; attempt++)); do
        if curl -fsS http://127.0.0.1:38080/actuator/health >/dev/null 2>&1; then
            return
        fi
        sleep 2
    done
    echo "P2 app did not become healthy" >&2
    return 1
}

wait_consumers() {
    local expected_main="$1" expected_bulk="$2" report="$3"
    for ((attempt = 0; attempt < 50; attempt++)); do
        docker exec imticket-notify-p2-rabbitmq-1 rabbitmqctl -q list_queues name consumers --no-table-headers > "$report"
        if awk -v main="$expected_main" -v bulk="$expected_bulk" '
            $1 == "notification.email" && $2 == main { main_found = 1 }
            $1 == "notification.email.bulk" && $2 == bulk { bulk_found = 1 }
            END { exit !(main_found && (bulk == 0 || bulk_found)) }
        ' "$report"; then
            return
        fi
        sleep 2
    done
    echo "P2 consumer counts did not reach the expected topology" >&2
    return 1
}

set -a
source .env
set +a
export P2_MEASURE_CONFIRM_LATENCY=1 P2_DRAIN_TIMEOUT_SECS=120

case "${1:-all}" in
    shared|jvm|queues|all) ;;
    *) echo "Use shared, jvm, queues, or all" >&2; exit 2 ;;
esac

if [[ ${1:-all} == shared || ${1:-all} == all ]]; then
    wait_app
    wait_consumers 3 0 output/shared-consumers.tsv
    python3 -u run.py pilot shared
fi

if [[ ${1:-all} == jvm || ${1:-all} == all ]]; then
    export P2_SPLIT_JVM=1
    "${split[@]}" up -d --no-deps app
    wait_app
    "${split[@]}" up -d --no-deps worker-confirm worker-bulk
    wait_consumers 3 0 output/jvm-consumers.tsv
    python3 -u run.py pilot jvm
fi

if [[ ${1:-all} == queues || ${1:-all} == all ]]; then
    export P2_SPLIT_JVM=1
    export P2_BULK_QUEUE=notification.email.bulk P2_BULK_DLQ=notification.email.bulk.dlq
    export P2_INJECTOR_ROUTING_KEY=notification.bulk P2_BULK_DLX_KEY=notification.bulk.failed
    "${split[@]}" up -d --no-deps worker-bulk
    wait_consumers 1 2 output/queues-consumers.tsv
    python3 -u run.py pilot queues
fi
