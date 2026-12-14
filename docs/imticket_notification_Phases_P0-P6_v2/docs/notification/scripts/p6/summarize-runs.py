#!/usr/bin/env python3
"""Generate the final evidence table and SLO chart from saved load decisions."""
import argparse
import csv
import json
from pathlib import Path
import statistics

SCENARIOS = ("normal-1", "normal-2", "normal-3", "bulk-300", "bulk-1000", "fanout", "peak")
DISPLAY = ("Normal 1", "Normal 2", "Normal 3", "Bulk 300/s", "Bulk 1000/s", "Fan-out", "Peak 3000 VU")
ROOT = Path(__file__).resolve().parents[6]
POLICY = json.loads((ROOT / "k6/config/slo.json").read_text())


def summarize(directory, output):
    rows = []
    for name in SCENARIOS:
        source = directory / name / "baseline/decision.json"
        if not source.is_file():
            continue
        result = json.loads(source.read_text())
        audit = result["audit"]
        times = result["durationsMs"]
        goals = result["bookingSlo"]
        peak = name == "peak"
        row = {
            "run": name,
            "journeysStarted": audit["journeyStarts"], "journeysFinished": audit["journeyFinished"],
            "confirmedReservations": audit["bookingConfirmedApplied"], "reservedSeats": audit["reservedSeats"],
            "bookingTps": audit["bookingTps"], "sortOfRun": "peak" if peak else "normal",
            "bookingGate": goals.get("bookingStatus", "unverified"),
            "emailGate": result["email"]["status"], "smsGate": result["sms"]["status"],
            "bulkGate": result.get("bulk", {}).get("status", "-"),
            "admissionGate": result.get("admission", {}).get("status", "-"),
            "correctResponses": goals.get("correctResponses", {}).get("good"),
            "attemptedResponses": goals.get("correctResponses", {}).get("total"),
            "droppedIterations": goals.get("droppedIterations", {}).get("count"),
            "emailAccepted": result["email"]["accepted"], "smsAccepted": result["sms"]["accepted"],
            "inboxConfirmations": audit["inboxConfirmations"],
            "bulkAccepted": audit["bulkAccepted"], "bulkSent": audit["bulkSent"],
            "integrityPassed": audit["integrityPassed"], "seatViolations": audit["seatViolations"],
            "fanoutInbox": result["prerequisites"].get("fanout", {}).get("inbox"),
            "peakEmailReady": result["queuePeak"]["ready"].get("notification.email"),
            "peakEmailUnacked": result["queuePeak"]["unacked"].get("notification.email"),
            "observedAfterWorkloadMs": (result["drain"]["atMs"] - audit["bookingEndMs"]
                                         if audit["bookingEndMs"] else None),
        }
        for api in ("seat-map", "pre-reserve", "payment-verify", "queue-wait"):
            for band in ("p95", "p99"):
                row[f"{api}-{band}-ms"] = times.get(api, {}).get(band)
        for channel in ("email", "sms", "bulk"):
            for band in ("p95", "p99"):
                row[f"{channel}-{band}-ms"] = result.get(channel, {}).get("quantilesMs", {}).get(band)
        rows.append(row)

    if not rows:
        raise ValueError("No measured scenario decision files")
    with (output / "metrics.csv").open("w", newline="") as stream:
        csv_writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        csv_writer.writeheader()
        csv_writer.writerows(rows)
    normal = [row for row in rows if row["run"].startswith("normal-")]
    overall = {
        "scenarios": rows,
        "normalP95MediansMs": {api: statistics.median(row[api + "-p95-ms"] for row in normal)
                                for api in ("seat-map", "pre-reserve", "payment-verify", "email", "sms")}
        if normal else {},
    }
    (output / "load-results.json").write_text(json.dumps(overall, indent=2) + "\n")
    return rows


def draw(rows, output):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    from matplotlib.ticker import FuncFormatter

    fig, axes = plt.subplots(2, 1, figsize=(10, 6.8), sharex=True)
    lines = (
        (axes[0], ("seat-map", "pre-reserve", "payment-verify"), ("Seat map", "Seat claim", "Payment verification")),
        (axes[1], ("email", "sms", "bulk"), ("Confirmation email", "Confirmation SMS", "Bulk email")),
    )
    for axis, names, titles in lines:
        for i, (metric, title) in enumerate(zip(names, titles)):
            ratios = []
            for row in rows:
                value = row[f"{metric}-p95-ms"]
                if metric in {"email", "sms", "bulk"}:
                    policy = POLICY["notification"]["bulk" if metric == "bulk" else "confirmation"]
                    limit = policy["acceptanceSeconds"]["p95"] * 1000
                else:
                    limit = POLICY["booking"][row["sortOfRun"]]["latencyMs"][metric]["p95"]
                ratios.append(value / limit if value is not None and value > 0 else float("nan"))
            axis.plot(range(len(rows)), ratios, marker=("o", "s", "^")[i], linewidth=1.6, label=title)
        axis.axhline(1, color="#9b3131", linestyle="--", linewidth=1, label="SLO limit")
        axis.set_yscale("log")
        axis.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:g}×"))
        axis.grid(axis="y", alpha=.17)
        axis.set_ylabel("Observed p95 / limit")
        axis.legend(loc="best", frameon=False, ncol=2)
    axes[1].set_xticks(range(len(rows)), [DISPLAY[SCENARIOS.index(row["run"])] for row in rows], rotation=15)
    fig.suptitle("Imticket-v2 P6 latency against its SLO")
    fig.text(.055, .023, "OCI isolated application, local load over SSH. Notification timing ends at the ACCEPTED commit.",
             fontsize=8)
    fig.tight_layout(rect=(0, .06, 1, .94))
    fig.savefig(output / "p6-slo.png", dpi=165)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    draw(summarize(args.work, args.output), args.output)
