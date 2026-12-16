# V2 booking writes under MySQL response delay · Exec

## Result

Three repeats completed for each RC delay cell against the dedicated OCI lab: V2 `WRITE_THROUGH`, a disposable 1,000-seat fixture, one baseline pre-reserve and one delayed pre-reserve per run. The injected fault was one-way MySQL egress latency. No payment-provider call was made.

| Injected MySQL delay | Baseline median (range) | Delayed pre-reserve median | Range | HTTP success | Hikari timeout delta / pending peak | Cache callback |
|---:|---:|---:|---:|---:|---:|---|
| 100 ms | 166.7 ms (82.1–175.0) | 1,349.3 ms | 1,346.6–1,351.7 ms | 3/3 | 0 / 0 | warm-map `write_through_updated` +1 in each run |
| 1,000 ms | 185.9 ms (119.7–189.6) | 13,055.3 ms | 13,054.7–14,136.1 ms | 3/3 | 0 / 0 | 2-second map TTL expired; `write_through_cold` +1 in each run |

All six qualified runs returned a `PENDING_PAYMENT` reservation, one successful idempotency record, one seat link, and a physical `LOCKED` seat. Same-key replay returned the original reservation, and the public map showed `LOCKED` for both the baseline and delayed booking. Every fixture was reconciled and removed; the MySQL veth qdisc returned to `noqueue`.

## Interpretation

The 100ms cell kept the warmed seat map alive long enough for the after-commit callback to update it. In the 1,000ms cell, the booking path still completed, but its roughly 13.1–14.1 second latency exceeded the two-second map TTL. The callback therefore used its cold path and the map was repopulated from the database. Hikari timeout and sampled pending remained zero in these single-request runs.

The 1,000ms requests are near the 15-second client timeout used by the main load workload. This probe used a 120-second one-off HTTP timeout and no concurrency, so it shows a latency sensitivity and does not measure the probability of 15-second timeouts or establish booking capacity under load.

MySQL status deltas are server-global counters for each short measurement window, not per-seat or per-request attribution. They are retained as supporting evidence in the raw JSON and processed CSV.

## Harness failures and exclusions

Two initial attempts remain in raw results and are excluded from the six-run pass counts:

- The first stopped before fixture creation because the helper requested a profile absent from `k6/config/profiles.json`. The V2-only probe was changed to use the existing `musical-low` 1,000-seat fixture.
- The second successfully committed the delayed booking and recorded its DB state, but the harness then failed while parsing Hikari metrics. The delay was removed, the fixture was reconciled and deleted, and the Hikari parser was corrected before the primary repeats.

Neither failed attempt is presented as a successful measurement. Both raw records are preserved beside the qualified runs.

## Reproduction

From the repository root, with the dedicated OCI lab selected:

```bash
./experiments/cache-fault-tolerance/scripts/run-v2-booking-delay.sh 3 RC 100
./experiments/cache-fault-tolerance/scripts/run-v2-booking-delay.sh 3 RC 1000
python3 experiments/cache-fault-tolerance/scripts/summarize-v2-booking-delay.py
```

Each runner invocation stops and removes only the dedicated Compose containers on exit and retains named volumes. The probe removes its network delay in a cleanup path and refuses to overwrite an existing result directory.

## Evidence

- Plan: [booking-write-delay-plan.md](booking-write-delay-plan.md)
- Raw records, including the two harness failures: [V2 RC delay cells](../../../../experiments/cache-fault-tolerance/raw-results/v2-booking-write-delay/v2/RC/)
- Regenerated summary: [v2-booking-write-delay.csv](../../../../experiments/cache-fault-tolerance/processed-results/v2-booking-write-delay.csv)
- Probe and runner: [v2_booking_delay_probe.py](../../../../experiments/cache-fault-tolerance/scripts/v2_booking_delay_probe.py), [run-v2-booking-delay.sh](../../../../experiments/cache-fault-tolerance/scripts/run-v2-booking-delay.sh)

## Limits and remaining V2 gates

This result covers a single RC application instance and one booking request at a time. It does not verify real PG behavior, a crash after a provider approval reaches the application but before local commit, a process crash between DB commit and Redis callback completion, multi-instance stale-fill or ordering races, sustained booking traffic, volume loss, or Queue Redis data loss/failover. The 1,000ms cell also exercises the callback's cold-cache path after TTL expiry; it does not test Redis unavailability during that callback. V2 remains `HOLD / Unverified` pending these broader integrity and recovery gates.
