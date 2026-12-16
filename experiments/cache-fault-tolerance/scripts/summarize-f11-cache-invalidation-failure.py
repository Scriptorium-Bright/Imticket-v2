"""Regenerate the F11 callback-failure summary from immutable run JSON."""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "experiments/cache-fault-tolerance/raw-results/f11-cache-invalidation-failure"
DEST = ROOT / "experiments/cache-fault-tolerance/processed-results/f11-cache-invalidation-failure-summary.csv"

FIELDS = [
    "cohort", "version", "mode", "isolation", "repeat", "passed_assertions", "total_assertions",
    "first_booking_committed", "callback_failure_observed", "stale_available_map_observed",
    "stale_elapsed_seconds", "cache_pttl_after_stale_read_ms", "competing_http_status",
    "competing_error_code", "active_reservations", "active_seat_links", "physical_seat_after_commit",
    "physical_seat_after_competing_booking",
    "map_after_ttl", "pending_jobs_after_recovery", "acl_restored", "all_assertions_passed",
    "source_result_json",
]


def records():
    files = sorted(SOURCE.glob("v*/RC/*/result.json"))
    grouped = {}
    for path in files:
        grouped.setdefault(path.parts[-4], []).append(path)
    primary = {path for group in grouped.values() for path in group[-3:]}
    for path in files:
        result = json.loads(path.read_text())
        verdict = result.get("verdict", {})
        acl_exact = (result.get("acl_after_restore") == result.get("acl_before")
                     and result.get("script_permissions_after_restore") == {"eval": "OK", "evalsha": "OK"})
        competitor = result.get("competing_booking", {})
        after_commit = result.get("database_after_commit", {})
        database = result.get("database_after_competing_booking", {})
        passed = sum(value is True for key, value in verdict.items() if key != "acl_restored") + int(acl_exact)
        yield {
            "cohort": "primary" if path in primary else "pilot_or_prior",
            "version": path.parts[-4],
            "mode": result.get("mode", ""),
            "isolation": result.get("isolation", ""),
            "repeat": result.get("repeat", ""),
            "passed_assertions": passed,
            "total_assertions": len(verdict),
            "first_booking_committed": verdict.get("first_booking_committed", False),
            "callback_failure_observed": verdict.get("cache_callback_failure_observed", False),
            "stale_available_map_observed": verdict.get("stale_available_map_observed", False),
            "stale_elapsed_seconds": result.get("stale_elapsed_seconds", ""),
            "cache_pttl_after_stale_read_ms": result.get("cache_after_stale_read", {}).get("pttl_ms", ""),
            "competing_http_status": competitor.get("http_status", ""),
            "competing_error_code": competitor.get("body", {}).get("errorCode", ""),
            "active_reservations": database.get("active_reservations", ""),
            "active_seat_links": database.get("active_seat_links", ""),
            "physical_seat_after_commit": after_commit.get("physical_seat", ""),
            "physical_seat_after_competing_booking": database.get("physical_seat", ""),
            "map_after_ttl": result.get("map_after_ttl", {}).get("seat_status", ""),
            "pending_jobs_after_recovery": result.get("database_after_recovery", {}).get("pending_jobs", ""),
            "acl_restored": acl_exact,
            "all_assertions_passed": bool(verdict) and passed == len(verdict),
            "source_result_json": path.relative_to(ROOT).as_posix(),
        }


def main():
    DEST.parent.mkdir(parents=True, exist_ok=True)
    rows = list(records())
    with DEST.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} F11 rows to {DEST.relative_to(ROOT)}")
    primary = [row for row in rows if row["cohort"] == "primary"]
    print(f"Primary assertions passed: {sum(row['all_assertions_passed'] for row in primary)}/{len(primary)}")


if __name__ == "__main__":
    main()
