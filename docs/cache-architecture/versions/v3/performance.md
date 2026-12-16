# V3 Performance

## Scope

1,000-seat / 1,500-user reselection workload; RR and RC, three runs each. See [full V3 Exec](../../../seat-cache/P1_Rerun_1000_1500_V3_Exec.md) and [integrated comparison](../../comparison/performance-comparison.md).

| Isolation | successful booking p95 | seat-map p95 | system-error journeys median (range) | MySQL SELECT / rows read / UPDATE | Redis hit ratio | pending / drain |
|---|---:|---:|---:|---|---:|---|
| RR | 15,668 ms | 15,001 ms | 136 (93–345) | 20,294 / 951k / 4,904 | 61.4% | 663–709 / 72–77 s |
| RC | 14,704 ms | 15,001 ms | 125 (83–335) | 20,502 / 918k / 4,936 | 61.9% | 700–732 / 76–80 s |

MySQL `Com_update` was lower than V0, but work moved to a projection queue whose post-load drain took over a minute in this workload. Fault evidence is separate in [V3 fault record](fault-tolerance.md).

## Limitations

Three repeats per isolation; shared OCI host; host I/O not service-attributed; API post-run inventory GET 403, with DB snapshot used instead. Raw paths are in the V3 Exec.
