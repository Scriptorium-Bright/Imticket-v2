#!/usr/bin/env python3
"""Summarize F05 duplicate projection-job results from retained run JSON."""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "experiments/cache-fault-tolerance/raw-results/f05-writeback-job-order"
OUTPUT = ROOT / "experiments/cache-fault-tolerance/processed-results/f05-writeback-job-order-summary.csv"


def main():
    rows = []
    for verify_path in sorted(SOURCE.glob("v*/RC/*/f05-verification.json")):
        directory = verify_path.parent
        injected = json.loads((directory / "f05-injection.json").read_text())
        verified = json.loads(verify_path.read_text())
        db = verified["database_after_drain"]
        rows.append({
            "version": verify_path.parts[-4],
            "run_id": directory.name,
            "jobs_before": injected["jobs_before"],
            "duplicate_jobs_added": injected["jobs_after_duplicate_injection"] - injected["jobs_before"],
            "jobs_before_worker": injected["jobs_after_duplicate_injection"],
            "created_at_order_reversed": injected["created_at_order_is_not_id_order"],
            "reservation": db["reservation_status"],
            "payment": db["payment_status"],
            "physical_seat": db["seat_status"],
            "seat_links": db["seat_links"],
            "payment_attempts": db["payment_attempts"],
            "pending_jobs_after": db["pending_jobs"],
            "map_after": verified["map_after_drain"],
            "all_invariants_match": verified["all_invariants_match"],
            "source_injection": (directory / "f05-injection.json").relative_to(ROOT).as_posix(),
            "source_verification": verify_path.relative_to(ROOT).as_posix(),
        })
    if len(rows) != 6:
        raise SystemExit(f"Expected 6 qualified F05 rows (V3/V4 × 3); found {len(rows)}")
    if not all(row["all_invariants_match"] for row in rows):
        raise SystemExit("At least one F05 invariant check failed; inspect raw evidence")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for version in sorted({row["version"] for row in rows}):
        selected = [row for row in rows if row["version"] == version]
        print(f"{version}: {sum(row['all_invariants_match'] for row in selected)}/3; duplicate jobs={selected[0]['jobs_before_worker']}; final pending=0")
    print(f"wrote {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
