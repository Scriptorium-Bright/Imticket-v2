# V1 Performance

## Scope

1,000-seat / 1,500-user reselection workload; RR and RC, three runs each. See [full V1 Exec](../../../seat-cache/P1_Rerun_1000_1500_V1_Exec.md) and [integrated comparison](../../comparison/performance-comparison.md).

| Isolation | successful booking p95 | seat-map p95 | system-error journeys median (range) | MySQL SELECT / rows read / UPDATE | Redis hit ratio |
|---|---:|---:|---:|---|---:|
| RR | 16,968 ms | 10,129 ms | 29 (0–273) | 16,076 / 430k / 5,938 | 63.3% |
| RC | 14,250 ms | 13,182 ms | 52 (4–212) | 15,654 / 470k / 5,820 | 62.0% |

Seat-map p95 varied near timeout in some repetitions. DB rows-read median fell from V0, but map latency did not consistently improve. Fault evidence is separate in [V1 fault record](fault-tolerance.md).

## Limitations

Three repeats per isolation; shared OCI host; host I/O not service-attributed; API post-run inventory GET 403, with DB snapshot used instead. Raw paths are in the V1 Exec.
