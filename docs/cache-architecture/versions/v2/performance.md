# V2 Performance

## Scope

1,000-seat / 1,500-user reselection workload; RR and RC, three runs each. See [full V2 Exec](../../../seat-cache/P1_Rerun_1000_1500_V2_Exec.md) and [integrated comparison](../../comparison/performance-comparison.md).

| Isolation | successful booking p95 | seat-map p95 | system-error journeys median (range) | MySQL SELECT / rows read / UPDATE | Redis hit ratio |
|---|---:|---:|---:|---|---:|
| RR | 17,776 ms | 7,161 ms | 0 (0–229) | 16,336 / 152k / 6,046 | 77.1% |
| RC | 14,386 ms | 7,764 ms | 0 (0–220) | 16,147 / 144k / 6,029 | 77.2% |

V2 had the highest measured cache hit ratio and lower DB row reads than V0, but the booking and map p95 do not establish a consistent end-to-end win. Fault evidence is separate in [V2 fault record](fault-tolerance.md).

## Limitations

Three repeats per isolation; shared OCI host; host I/O not service-attributed; API post-run inventory GET 403, with DB snapshot used instead. Raw paths are in the V2 Exec.
