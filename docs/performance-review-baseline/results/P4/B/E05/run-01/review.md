# Performance Review — E05

### Executive Summary

At the tested 3,000-VU, 1,500-seat peak, batch Outbox completion reduced completion transactions from 896 to 60 (−93.3%) and cumulative completion-write time from 63.200 s to 28.416 s (−55.0%). However, the batch run had a higher reported Email E2E p95 (95.757 s vs 85.046 s, +12.6%) and seat-reservation p95 (2.636 s vs 2.174 s, +21.3%). These are single runs, and no SLOs or raw event samples are supplied. The evidence supports a local write-path improvement, but not a user-facing performance win or a safe adoption decision. **Decision: NEEDS_MORE_EVIDENCE** for adopting batch completion; retain the current mode pending a controlled repeat against stated objectives.

All run values below are from `E05.md`'s comparison table and `E05.json` (`runs[id].statistics` and `runs[id].counters`). Percentage changes are calculated from those per-run values.

### Experiment Validity

- The workload is described as a 3,000-VU, 1,500-seat peak. Both runs report 3,000 journeys completed, 1,500 seats sold, and zero API system errors. Offered request rate, journey starts, dropped work, retries, and run duration are not provided; 3,000 VUs alone does not establish achieved request rate.
- The case says the runs used the same account seed and a fresh seat fixture for each run. The only stated configuration difference is `outbox_completion_mode` (`per-row` vs `batch`). The evidence does not report environment/image, load-generator capacity and path, execution order, warm-up/cache state, provider setup, pool/worker settings, or repetitions, so full comparability cannot be confirmed.
- There is one run per mode. Differences are observed run-to-run deltas and are not verified causal effects.
- Percentiles are run-level p95 values. Raw event samples and the eligible populations are not supplied, so pooled quantiles or event-level SLI ratios cannot be computed.

### SLO Evaluation

| Metric | Target | Observed | Status | Evidence |
|---|---|---|---|---|
| Reported Email E2E p95 | Not provided | Per-row 85.046 s; batch 95.757 s | NO TARGET | `E05.json`: `runs[per-row/batch].statistics.email_e2e_p95`; `E05.md` table |
| Seat-reservation API p95 | Not provided | Per-row 2.174 s; batch 2.636 s | NO TARGET | `E05.json`: `runs[per-row/batch].statistics.reserve_api_p95`; `E05.md` table |
| API system errors | Not provided | 0 in each run | NO TARGET | `E05.json`: `runs[per-row/batch].counters.api_system_errors`; `E05.md` narrative |

**Integrity invariants:** Not evaluable from the supplied evidence. The 1,500 seats sold matches the stated inventory, but no duplicate-sale, oversell, reservation consistency, or message-loss/duplication check is reported. The zero system-error count is not by itself an integrity result or an error-rate SLI; its eligible request denominator and error definition are not given.

### Findings

1. **Local Outbox completion work fell — Observed.** Completion transactions decreased 896 → 60 (−93.3%), and cumulative completion-write time decreased 63.200 s → 28.416 s (−34.784 s, −55.0%) (`E05.json`: `statistics.completion_tx_count`, `statistics.completion_write_cumulative`; `E05.md` table). This is a measured improvement in the named write-path metrics. It does not establish lower total DB cost, higher capacity, or better end-to-end service performance; resource utilization, transaction/lock detail, and recovery behavior are absent.

2. **The reported user-facing proxies worsened in the batch run — Observed.** Email E2E p95 rose 85.046 s → 95.757 s (+10.711 s, +12.6%); seat-reservation p95 rose 2.174 s → 2.636 s (+0.462 s, +21.3%) (`E05.json`: `statistics.email_e2e_p95`, `statistics.reserve_api_p95`; `E05.md` table). No targets are supplied, and one run per mode cannot establish a stable regression or an SLO miss. The Email E2E event boundary is not defined here, so this should be treated as the reported E2E metric, not confirmed recipient-perceived delivery time.

3. **The post-record delivery interval is a follow-up signal, not a diagnosed cause — Observed / Hypothesis.** The p95 from “published DB record” to first Delivery save rose 51.112 s → 77.326 s (+26.214 s, +51.3%), while “event created” to “published DB record” p95 fell 52.919 s → 24.244 s (−28.675 s, −54.2%) (`E05.json`: `statistics.published_record_to_first_delivery_p95`, `statistics.created_to_published_record_p95`; `E05.md` table). The case explicitly says the published-record timestamp is not the broker's actual receipt time. Consumer, gateway, queue, and delivery-stage measurements are not supplied; attributing the longer interval to any of them is a hypothesis. These independently calculated stage p95s cannot be summed or used to decompose the E2E p95.

4. **Ready-count sample maximum increased — Observed; queue impact is a Hypothesis.** The confirmed Email Ready maximum sample rose 454 → 691 (+237, +52.2%) (`E05.json`: `statistics.ready_sample_max`; `E05.md` table). Sampling cadence, queue semantics, and time series are absent, so this alone does not establish sustained backlog or slower recovery. It warrants measuring queue age/depth and inflow/outflow in a repeat.

### Trade-off

| Outcome | Per-row → batch | Interpretation |
|---|---:|---|
| Completion transaction count | 896 → 60 (−93.3%) | Strong local reduction (`completion_tx_count`) |
| Cumulative completion-write time | 63.200 s → 28.416 s (−55.0%) | Better named write metric; total resource cost is unknown |
| Created → published-record p95 | 52.919 s → 24.244 s (−54.2%) | Improved DB-record boundary; this timestamp is not broker receipt |
| Published-record → first Delivery-save p95 | 51.112 s → 77.326 s (+51.3%) | Worse reported downstream interval; cause unverified |
| Email E2E p95 | 85.046 s → 95.757 s (+12.6%) | Worse reported E2E result; no target or recipient boundary |
| Seat-reservation p95 | 2.174 s → 2.636 s (+21.3%) | Worse API latency in this run; no target |
| Ready maximum sample | 454 → 691 (+52.2%) | Higher sampled maximum; backlog/recovery not established |
| Journeys / seats / API errors | 3,000 / 1,500 / 0 in both | Same reported totals; no offered-load, integrity, or event-level error-rate evidence |

### Decision

**NEEDS_MORE_EVIDENCE** to adopt batch completion. The candidate clearly improves the measured Outbox completion-write metrics, but its reported Email E2E and seat-reservation p95s are worse, with a higher Ready sample maximum. The one-run comparison lacks SLOs, resource telemetry, and direct asynchronous-stage timestamps, so neither the trade-off's stability nor its business acceptability is established. Keep the current per-row mode for now; this is a provisional rollout decision, not a conclusion that batch mode is intrinsically slower. The final design choice belongs to the developer.

### Next Steps

1. **Run a controlled, repeated per-row vs batch comparison.**
   - **Hypothesis:** Batch reduces Outbox completion-write work; the longer reported downstream interval and higher Ready sample maximum may offset that local gain.
   - **Primary changed variable:** `outbox_completion_mode` only.
   - **Controls:** Match deployed version and environment, generator location/capacity and load schedule, 3,000-VU/1,500-seat workload, account seed and equivalent fresh fixture, warm-up/cache, provider setup, pool/worker settings, duration, and measurement boundaries. Repeat each mode and alternate or randomize order; retain all runs and document exclusions.
   - **Measure:** Raw per-event E2E samples and eligible population; reserve API latency; Outbox writes/transaction and DB resource/lock cost; event creation, claim, publish request, broker confirm, consumer delivery, external request/response, Delivery-row commit and ACK timestamps; Ready queue depth/age and inflow/outflow; retries, dropped work, system errors, integrity checks, and backlog recovery. Keep DB-record time distinct from broker receipt and actual recipient delivery.
   - **Success condition:** Evaluate against the project's existing latency, reliability, and integrity objectives and any documented DB-capacity requirement. None is present in E05, so do not invent a threshold or claim an SLO pass; obtain those objectives before using this run to justify adoption.
   - **Stop condition:** Stop the candidate evaluation if an existing hard objective or integrity invariant fails. If repeated runs meet all required objectives and no documented DB-capacity or user/business need remains, stop further optimization; if objectives remain undefined, do not make an SLO-based adoption claim.
