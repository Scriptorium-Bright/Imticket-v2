#!/usr/bin/env python3
"""Build a per-run CSV for the controlled F05 worker transaction rollback test."""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "experiments/cache-fault-tolerance/raw-results/f05-writeback-rollback"
OUT = ROOT / "experiments/cache-fault-tolerance/processed-results/f05-writeback-rollback-summary.csv"
FIELDS = ["version", "run_id", "atomic_rollback_observed", "trigger_removed",
          "final_reservation", "final_payment", "final_physical_seat", "final_map",
          "final_pending_jobs", "recovered_after_fault", "raw_result"]


def main():
    rows = []
    for version_dir in sorted(RAW.glob("v*")):
        for path in sorted(version_dir.glob("RC/*/f05-rollback-verification.json")):
            result = json.loads(path.read_text())
            final = result.get("final_database", {})
            rows.append({
                "version": version_dir.name,
                "run_id": path.parent.name,
                "atomic_rollback_observed": result.get("atomic_rollback_observed"),
                "trigger_removed": result.get("trigger_removed"),
                "final_reservation": final.get("reservation"),
                "final_payment": final.get("payment"),
                "final_physical_seat": final.get("physical_seat"),
                "final_map": result.get("final_map"),
                "final_pending_jobs": final.get("pending"),
                "recovered_after_fault": result.get("recovered_after_fault_removed"),
                "raw_result": str(path.relative_to(ROOT)),
            })
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    for version in sorted({row["version"] for row in rows}):
        group = [row for row in rows if row["version"] == version]
        print(f"{version}: runs={len(group)}, rollback={sum(row['atomic_rollback_observed'] is True for row in group)}/{len(group)}, recovered={sum(row['recovered_after_fault'] is True for row in group)}/{len(group)}")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(rows)} runs)")


if __name__ == "__main__":
    main()
