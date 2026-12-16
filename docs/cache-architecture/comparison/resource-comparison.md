# Resource Efficiency Comparison · available evidence

## Measured evidence

The P1 matrix used a 1,000-seat / 1,500-user workload, three repeats per isolation. Values below are per-condition medians from global MySQL counters; they are not physical disk I/O and the host was shared by application and load generator.

| Version | MySQL rows read RR / RC | MySQL updates RR / RC | Seat Redis hit ratio RR / RC | F06 rows read cold / warm |
|---|---:|---:|---:|---:|
| V0 | 1.959M / 1.846M | 5,956 / 5,794 | N/A | 3,200 / 3,200 |
| V1 | 430k / 470k | 5,938 / 5,820 | 63.3% / 62.0% | 50 / 0 |
| V2 | 152k / 144k | 6,046 / 6,029 | 77.1% / 77.2% | 50 / 0 |
| V3 | 951k / 918k | 4,904 / 4,936 | 61.4% / 61.9% | 50 / 0 |
| V4 | 915k / 998k | 4,732 / 4,826 | 63.0% / 62.2% | 50 / 0 |

V1/V2 show fewer rows read than V0 in this run set; V3/V4 show fewer updates with more projection work. These differences do not by themselves establish lower total resource consumption or unit cost per successful booking. V3/V4 had higher query/row-read activity than V1/V2 and material write-back drain time. V4 also had repeat RR deadlocks.

## Missing measurements

F06 measured response latency and MySQL rows-read deltas only. It did not sample CPU/memory peaks, service-attributed storage I/O, network bytes, connection/thread saturation, or 1,500-user cache stampede. Host `iostat` is not attributable to MySQL or Redis. Redis keyspace misses for V3/V4 included empty intent-hash lookups and are not equivalent to seat-map cache misses.

F13 measured Redis dataset pressure with a 4 MiB maxmemory setting, 192×64 KiB synthetic writes, eviction/error counters and cache-key recovery. It verifies the configured Redis policy behavior but does not measure host memory pressure, CPU cost, RSS/container OOM, or resources per successful booking. It is not eligible for a resource-efficiency score.

## Evaluation status

Resource efficiency scores are **not issued**. The quality attribute rubric requires same-workload attribution across DB, Redis, application and device I/O per successful request. The available partial counters are shown as evidence only; missing metrics are not treated as zero.

Evidence: [P1 comparison](performance-comparison.md) · [F06 raw and processed results](../../../experiments/cache-fault-tolerance/processed-results/f06-cold-cache-summary.csv) · [OCI environment limits](../experiment-environment.md).
