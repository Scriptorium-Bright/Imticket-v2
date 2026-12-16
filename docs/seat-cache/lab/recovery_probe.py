"""One disposable booking to check app/Redis crash recovery of the MySQL projection queue."""

import argparse
import importlib
import json
import os
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "k6" / "scripts"))

from common import positive_integer, result_now, write_json
from fixture_cleanup import clean_fixture, execute_sql
from preparation import api_data, queue_preflight, token_pool_from_env
from test_accounts import prepare_accounts


def snapshot(identity):
    seat = positive_integer(identity["seat_id"], "seat id")
    reservation = positive_integer(identity["reservation_id"], "reservation id")
    order = positive_integer(identity["order_id"], "order id")
    sql = f"""
SELECT JSON_OBJECT(
    'physical_seat', s.seat_status, 'reservation', r.reservation_status, 'payment', p.status,
    'attempts', (SELECT COUNT(*) FROM payment_attempt WHERE payment_order_id = p.id),
    'pending', (SELECT COUNT(*) FROM seat_projection_job))
FROM seat s JOIN reserved_seat rs ON rs.seat_id = s.id
JOIN reservation r ON r.id = rs.reservation_id JOIN payment_order p ON p.reservation_id = r.id
WHERE s.id = {seat} AND r.id = {reservation} AND p.id = {order};
SELECT 'K6_RECOVERY_SNAPSHOT';
"""
    return json.loads(execute_sql(sql, "K6_RECOVERY_SNAPSHOT", timeout=10).splitlines()[0])


def stage(output):
    if execute_sql("SELECT COUNT(*) FROM seat_projection_job; SELECT 'K6_RECOVERY_EMPTY';",
                   "K6_RECOVERY_EMPTY", timeout=10).splitlines()[0] != "0":
        raise ValueError("The recovery probe requires an empty projection job table")
    base = os.environ["BASE_URL"]
    _, tokens = prepare_accounts(base, 1, 1, output.parent / "recovery-accounts.local.json")
    os.environ["TEST_TOKENS_FILE"] = str(tokens)
    os.environ["K6_QUEUE_ENABLED"] = "true"
    token = token_pool_from_env()[0]["accessToken"]
    fixture = importlib.import_module("prepare-fixture").prepare(
        "seat-cache-normal", ROOT / "k6/config/fixture-template.json", 30, output.parent / "fixture.env.sh")
    time_id = json.loads(fixture.read_text())["performance_time_id"]
    seat_id = json.loads((fixture.parent / "initial-seats.json").read_text())[0]["id"]
    token_key = uuid4().hex
    headers = {"X-Queue-Performance-Time": str(time_id)}

    def booking():
        reserved = api_data(base, "POST", "/api/reservations/pre-reserve",
                            {"performanceTimeId": time_id, "seatIds": [seat_id]}, token,
                            extra_headers={**headers, "Idempotency-Key": f"recovery-hold-{token_key}"})
        ready = api_data(base, "POST", "/api/payments/prepare", {"reservationId": reserved["id"]}, token,
                         extra_headers={**headers, "Idempotency-Key": f"recovery-pay-{token_key}"})
        path = f"/api/payments/{ready['paymentOrderId']}/verify"
        for _ in range(2):
            completed = api_data(base, "POST", path, {"providerPaymentId": ready["providerPaymentId"]}, token,
                                 extra_headers=headers)
            if completed["reservationStatus"] != "CONFIRMED" or completed["paymentStatus"] != "APPLIED":
                raise ValueError("The fake payment was not applied")
        return {"fixture": str(fixture), "time_id": time_id, "seat_id": seat_id,
                "reservation_id": reserved["id"], "order_id": ready["paymentOrderId"]}

    identity = queue_preflight(base, time_id, token, verify_admitted=booking)
    before = snapshot(identity)
    write_json(output, {"identity": identity, "before": before, "confirmed_at": result_now()})
    if before != {"physical_seat": "AVAILABLE", "reservation": "CONFIRMED", "payment": "APPLIED",
                  "attempts": 1, "pending": 2}:
        raise ValueError(f"Unexpected state before simulated crash: {before}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("stage", "observe", "clean"))
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    if args.action == "stage":
        stage(args.evidence)
    else:
        report = json.loads(args.evidence.read_text())
        if args.action == "observe":
            value = snapshot(report["identity"])
            print(json.dumps(value))
            if value != {"physical_seat": "RESERVED", "reservation": "CONFIRMED", "payment": "APPLIED",
                         "attempts": 1, "pending": 0}:
                raise SystemExit(1)
            try:
                base = os.environ["BASE_URL"]
                _, tokens = prepare_accounts(base, 1, 1, args.evidence.parent / "recovery-accounts.local.json")
                os.environ["TEST_TOKENS_FILE"] = str(tokens)
                token = token_pool_from_env()[0]["accessToken"]
                time_id = report["identity"]["time_id"]
                rows = queue_preflight(base, time_id, token, verify_admitted=lambda: api_data(
                    base, "GET", f"/api/seats/{time_id}", token=token,
                    extra_headers={"X-Queue-Performance-Time": str(time_id)},
                ))
                displayed = next(row["status"] for row in rows if row["id"] == report["identity"]["seat_id"])
            except (ValueError, OSError, StopIteration) as error:
                print(f"Recovered map could not be verified: {type(error).__name__}", file=sys.stderr)
                raise SystemExit(1) from None
            if displayed != "RESERVED":
                raise ValueError(f"Expected RESERVED in the rebuilt seat map, found {displayed}")
            report.update(after=value, rebuilt_map_status=displayed, observed_at=result_now())
            write_json(args.evidence, report)
        else:
            if "after" not in report:
                raise ValueError("Keep fixtures when recovery has not been verified")
            clean_fixture(report["identity"]["fixture"], "delete")
