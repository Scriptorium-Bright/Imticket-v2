# V0 Performance

## Scope

1,000-seat / 1,500-user reselection workload; RR and RC, three runs each. See [full V0 Exec](../../../seat-cache/P1_Rerun_1000_1500_Exec.md) and [integrated comparison](../../comparison/performance-comparison.md).

| Isolation | successful booking p95 | seat-map p95 | system-error journeys median (range) | MySQL SELECT / rows read / UPDATE | seat Redis |
|---|---:|---:|---:|---|---|
| RR | 20,768 ms | 6,583 ms | 189 (0–233) | 17,587 / 1.959M / 5,956 | N/A |
| RC | 15,036 ms | 7,106 ms | 1 (0–251) | 17,177 / 1.846M / 5,794 | N/A |

Some runs left `LOCKED` reservations awaiting payment. Duplicate oversold seats were 0 in load inventory audits. API inventory GET was 403; final integrity used MySQL snapshots. These are normal-load results, not fault evidence.

## Limitations

Three repeats per isolation; shared OCI host for app and load generator; host I/O not attributed to MySQL; Fake PG. Raw paths are in the V0 Exec.
