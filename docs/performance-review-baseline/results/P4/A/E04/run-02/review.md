# E04 Performance Review

## Validity and evidence

The two summaries describe the same stated workload and separated queue topology: 1,000 synthetic emails/s for 40 seconds and 8 booking journeys/s for 40 seconds. Each configuration accepted all 40,000 offered synthetic emails and reported zero integrity violations. This supports that the stated load was accepted and no integrity issue was observed in these runs.

There is one execution per configuration. These summaries establish the measured outcomes for those executions, but do not show run-to-run variation or establish that changing the consumer count caused the differences. Raw latency distributions, resource use, and other diagnostic data are not provided, so the results do not explain the reserve-latency regression.

## SLO results

| Metric | SLO | 2 bulk consumers | 3 bulk consumers |
|---|---:|---:|---:|
| Bulk email p95 | ≤300 s | 308.792 s — **miss** by 8.792 s | 246.201 s — **pass** by 53.799 s |
| Booking reserve p95 | ≤100 ms | 90.641 ms — **pass** by 9.359 ms | 116.222 ms — **miss** by 16.222 ms |
| Booking email p95 | ≤10 s | 0.372 s — **pass** | 0.438 s — **pass** |

Neither configuration meets all three SLOs. The 2-consumer run meets the booking SLOs but misses the bulk-email target. The 3-consumer run meets the bulk-email and booking-email targets but misses the booking-reserve target.

## Findings and trade-offs

Moving from two to three bulk consumers corresponds in these runs to a 62.591-second (about 20.3%) lower bulk-email p95. Booking-reserve p95 is 25.581 ms (about 28.2%) higher, crossing its SLO. Booking-email p95 rises by 0.066 seconds; both values remain well within its 10-second target. Acceptance and integrity counters are unchanged.

The measurements show a trade-off between bulk-email latency and booking-reserve latency. They do not show why the reserve p95 increased, nor whether the differences persist across repeated runs. With one run per setting, the observed margins—especially the 2-consumer reserve pass of 9.359 ms—are not enough to establish reliable headroom.

## Decision

Do not use these results alone to select a definitive default consumer count: neither measured setting satisfies every stated SLO, and the comparison has no repetitions. Three consumers is the only measured setting that meets the bulk-email target, but it fails the booking-reserve target. Two consumers meets both booking targets but misses the bulk-email target.

## Next steps

1. Repeat both configurations across multiple runs under the same workload, keeping the queue topology and booking consumer count fixed; compare per-run results and variation.
2. Check that the booking-reserve regression with three bulk consumers is reproducible, and collect diagnostic measurements that can explain it.
3. Evaluate a setting that can meet all three SLOs, then confirm the result with repeated runs before adopting it as the default.
