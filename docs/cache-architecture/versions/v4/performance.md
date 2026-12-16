# V4 Performance

## Scope

1,000-seat / 1,500-user reselection workload; RR and RC, three runs each. See [full V4 Exec](../../../seat-cache/P1_Rerun_1000_1500_V4_Exec.md) and [integrated comparison](../../comparison/performance-comparison.md).

| Isolation | successful booking p95 | seat-map p95 | system-error journeys median (range) | MySQL SELECT / rows read / UPDATE | Redis hit ratio | pending / drain |
|---|---:|---:|---:|---|---:|---|
| RR | 16,008 ms | 15,000 ms | 141 (101–370) | 19,467 / 915k / 4,732 | 63.0% | 0 / ~0.09 s |
| RC | 16,448 ms | 15,001 ms | 148 (122–383) | 19,601 / 998k / 4,826 | 62.2% | 0 / ~0.09 s |

RR worker batch failure deltas were 16/39/50 in the original three-run groups. A separate corrected three-run diagnostic reproduced MySQL deadlocks in `SeatProjectionWorker`; see [V4 fault record](fault-tolerance.md). Diagnostic runs are not merged into the performance matrix.

## Limitations

Three repeats per isolation; shared OCI host; host I/O not service-attributed; API post-run inventory GET 403, with DB snapshot used instead. Raw paths are in the V4 Exec and diagnostic record.
