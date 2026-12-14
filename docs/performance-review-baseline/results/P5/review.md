# P5 Actual Performance Review

## Evidence boundary

Reviewed only the supplied `p5-source-report.md`, `p5-structured-input.json`, and the bundled Performance Review skill/reference files. The report contains the experiment author's interpretations; this review treats its run summaries and trace descriptions as reported evidence, not raw telemetry. The JSON explicitly contains transcribed run summaries and no raw samples. No external files or expected evaluation materials were consulted.

The bundled helper was run on `p5-structured-input.json` and exited 0. It found all 12 supplied journey count reconciliations matched, emitted no SLO checks, and calculated descriptive run-to-run deltas. Its output does not infer causality, and its comparison deltas are not a substitute for raw observations.

## Executive Summary

Six `ballad-high / reselection` runs used 2,000 VUs, 1,500 seats, 200 workers, and a 30-connection Hikari pool. The test changed gzip in an A-B-B-A sequence at `acceptCount=100`, then changed only `acceptCount` to 4,096 for two gzip runs. All six runs report 2,000 journeys started and ended, with zero dropped iterations and guard stops (JSON `runs[].counters`).

The evidence supports two scoped findings. First, gzip reduced the reported response body from 158,337 bytes to about 8,843–8,846 bytes; sampled socket-write p95 changed from 5,533.259/5,236.961 ms without gzip to 0 ms with gzip (runs 1/4 versus 2/3). A time-aligned same-worker trace also reports an 8,373.347 ms socket write wait followed by a queue delay that overlapped it. Second, increasing `acceptCount` from 100 to 4,096 coincided in both paired comparisons with client resets falling to zero and reported listen-overflow counts falling to zero. These are credible findings for the tested setup, with the limits described below.

The final run still had 32 system failures in 2,000 journeys (31 request timeouts and one 403/invalid-JSON outcome), and its queue-offer-to-worker p95 was 5,223.593 ms. The report describes one direct Hikari-wait propagation case, but does not map all failed requests to their wait stages. No service SLO or production workload target is stated, so the results do not establish production readiness or a capacity limit.

**Decision: NEEDS_MORE_EVIDENCE** for production acceptance or capacity claims. Gzip and the larger listen backlog are supported candidate settings for this tested scenario; the remaining failures, long queue waits, and missing objective prevent an overall pass/fail decision.

## Experiment Validity

### Comparability

The supplied configs hold VUs, seats, workers, and Hikari pool constant across all runs. Runs 1 and 4 have gzip off and `acceptCount=100`; runs 2 and 3 have gzip on and `acceptCount=100`; runs 5 and 6 have gzip on and `acceptCount=4096` (JSON `runs[].config`). The report says the same input and one booking attempt per user were used, with HTTP timeout 10 seconds. The JSON's explicit comparisons change only gzip for runs 1/2 and 4/3, and only `acceptCount` for runs 3/5 and 2/6.

The gzip reversal (off, on, on, off) is useful against simple time/order drift, and the direction of the socket-wait and booking/failure results is consistent across the two off/on contrasts. There is only one run per point in those contrasts, however, so run-to-run variability is not quantified. The backlog change has two gzip-at-100 runs and two gzip-at-4096 runs; both paired comparisons show zero client resets at 4,096, but this remains a small cohort.

The journey counters reconcile for every run: 2,000 outcomes and 2,000 started/ended, with zero dropped iterations or guard stops (JSON `reconciliations` and `runs[].counters`). The helper independently checked all 12 numeric reconciliations with no mismatch. This establishes count consistency in the supplied summaries, not correctness of individual reservation records.

### Boundaries and missing controls

The workload is a closed 2,000-VU journey test. VU count and zero dropped iterations do not reveal offered or achieved RPS; test duration and a per-request arrival rate are not supplied. The package also lacks raw request samples, raw trace/log exports, build/image identifiers, host limits and placement, warm-up/cache state, and a complete run-level duration. The report gives k6 CPU and RSS ranges and notes possible generator contention; it does not provide enough context to rule that out or quantify server-side gzip cost. Measurement overhead was compared only at 50 VUs, so its overhead at the main load is unknown.

No runs are identified as excluded. The report says input hashes/seat counts were checked, fixture validation passed, and the server was restored after the experiment; those claims cannot be independently reproduced from the supplied run-summary JSON.

## SLO Evaluation

No service-level objective is provided. These finite load-test observations are not production SLO compliance results. The 10-second client timeout is a test setting, not a stated latency objective.

| Indicator | Target | Observed | Status | Evidence |
|---|---|---|---|---|
| System-failure-free journey rate; a booking or normal sold-out outcome counts as good | Not provided | Runs 1–6: 463/2,000 (23.15%); 1,730/2,000 (86.50%); 1,790/2,000 (89.50%); 411/2,000 (20.55%); 1,871/2,000 (93.55%); 1,968/2,000 (98.40%) | NO TARGET | JSON `booking_completed`, `sold_out`, and `system_failures`; report's outcome definitions |
| End-to-end latency | Not provided | No per-journey latency distribution or raw request samples supplied | NOT EVALUABLE | JSON has no E2E latency metric; report provides a 10-second timeout and internal stage summaries |
| Socket-write wait / Hikari acquisition / executor queue latency | Not provided | Run-level summaries only; socket p95 is based on a 10% sample, methods/JDBC on 20%; Hikari acquisition is reported as fully recorded | NO TARGET | JSON `statistics`; report's sampling and instrumentation description |

These journey rates are descriptive event-count indicators for this test because the input supplies exact journey outcomes and a denominator. They have no target or production time window. Do not count client resets again on top of system failures: the report defines resets as one failure type and avoids double counting.

### Integrity checks, separate from SLOs

- **Journey reconciliation:** supplied expected and actual outcome/start-end totals match 2,000 for every run; dropped and guard-stop counts are zero. This is a pass for the supplied count checks.
- **Seat inventory:** reported confirmed seats are 765, 1,500, 1,500, 669, 1,498, and 1,500 against 1,500 configured seats (JSON `confirmed_seats`). These counts do not show an over-capacity total, but they cannot prove seat uniqueness or absence of duplicate sales. The report says its inventory/fixture validations passed; underlying reservation identities are not in the package.
- **Process health:** the report states there was no application restart or OOM. That is a reported observation; no raw health or memory telemetry is supplied for independent review.

## Findings

### 1. Large response writes can occupy a worker and delay its queued successor

**Severity: High for the tested endpoint and load. Verification: Verified for the transcribed trace case; aggregate effect is observed and supported by controlled contrasts.**

The report's run-1 seat-lookup trace attributes 4.410 ms to JDBC execution, 6.111 ms to DB connection hold, and 8,373.347 ms to socket-write waiting; the same worker's thread CPU during that write call was 0.380 ms. The next request's queue residence lower bound was 7,477.290 ms, with 7,476.676 ms overlapping the preceding socket wait. This is direct, time-aligned evidence of a worker waiting on response output while its next queued task waits. The report also says the compressed/uncompressed bodies were content-matched and shrank from 158,337 to about 8.8 KB.

Across the two gzip contrasts, socket-write sampled p95 changed from 5,533.259 to 0 ms (run 1 to 2) and from 5,236.961 to 0 ms (run 4 to 3). System failures fell by 1,267 and 1,379 respectively, while bookings rose from 463 to 1,047 and from 411 to 1,055. These counts are in JSON `comparisons`/`runs[].statistics`; the helper reports the deltas as descriptive. The report says the 10% gzip socket samples had a maximum of 0 ms, while the JSON contains only the sampled p95 values and no samples. Do not generalize the sample to every response or call the summaries a pooled percentile.

The outcome change is consistent with the traced mechanism, but it does not isolate gzip's net reliability effect at `acceptCount=100`: client resets rose from 29 to 243 in the first contrast and from 111 to 139 in the second. Compression's CPU cost and server resource impact were not measured.

### 2. Listen-queue pressure contributed to connection resets under this setup

**Severity: High for connection acceptance at the tested burst. Verification: Verified as a contributing mechanism in the reported evidence; per-reset attribution remains unavailable.**

Changing only `acceptCount` from 100 to 4,096 in the supplied comparisons coincided with client resets changing 139→0 (run 3→5) and 243→0 (run 2→6). The report gives `ListenOverflows` of 1,395 and 2,161 for runs 3 and 2 respectively, then zero for runs 5 and 6; it reports 8080 LISTEN reset traces in run 3 and none in runs 5/6 (run 2's trace was not collected). Because the listen socket evidence has no peer tuple, no one-to-one mapping from a server reset to a client failure is available.

The change removes the reported reset/overflow signature, but it does not eliminate system failure. Request timeouts moved 71→128 (run 3→5) and 25→31 (run 2→6). Queue-offer-to-worker p95 increased 282.149 ms (+4.44%) and 226.028 ms (+4.52%) in those comparisons. Thus the lower total failure counts are largely explained by the disappearance of reset outcomes, while request timeout counts did not improve. The helper confirms these deltas but, by design, does not establish their cause.

### 3. Hikari acquisition wait can occupy a worker and delay its successor

**Severity: High as a remaining queueing mechanism. Verification: Verified for one transcribed request/worker chain; not established as the cause of all timeouts.**

For run 6 request `…-832-3`, the report describes 3,733.883 ms to obtain a DB connection versus 59.002 ms of JDBC execution. It identifies 3,733.855 ms in `ConcurrentBag.borrow`, with 0.347 ms of thread CPU during the wait. The same worker's next task had at least 5,165.638 ms of queue residence, including the full borrow wait. That is direct evidence of DB-pool acquisition wait propagating to one following task.

Run-level Hikari acquire p95 was 1,243.953 ms in run 5 and 941.810 ms in run 6; JDBC execute p95 was 62.992 and 60.662 ms respectively (JSON `statistics`). These are independent stage populations and must not be added to estimate end-to-end latency. The report says a seat-lookup subset of 5,297 returned connections before response start; raw events are unavailable here.

The client saw a 10-second timeout for the traced request while the server logged HTTP 409. That boundary/status difference needs exact request lifecycle correlation. One worker chain and high acquire p95 do not show what fraction of the 31 final-run timeouts involved Hikari, nor whether a larger pool would help or overload the database. The report itself says failed requests were not all joined to acquisition intervals.

### 4. Load-generator pressure and other failure causes remain hypotheses

**Severity: Medium uncertainty. Verification: Hypothesis.**

The report gives k6 CPU at roughly 689–727% across cores and RSS of 6.52–7.50 GiB, with no swap, and says body-validation p95 was 198–471 ms in gzip runs versus 13.327 seconds in an earlier execution whose conditions also differed. This leaves possible load-generator contention; it does not establish that generator pressure caused server failures or explain the earlier difference. The cause of the 403/invalid-JSON outcomes is not established. The final run's 31 request timeouts are also not fully attributed to queue wait, Hikari acquisition, or another stage.

## Trade-off

| Change or result | Benefit observed | Cost, regression, or limit |
|---|---|---|
| Gzip on | Body fell from 158,337 B to about 8,843–8,846 B; socket-wait summaries moved from multi-second p95 to 0 ms; booking outcomes improved in both gzip contrasts | At backlog 100, reset counts rose in both gzip comparisons. Gzip CPU cost and server CPU headroom were not measured; only sampled socket evidence is available |
| `acceptCount` 100→4,096 with gzip on | Both runs at 4,096 had zero client resets and zero reported listen overflows; total failures fell | Request timeouts remained and were slightly higher in both pairwise comparisons; executor queue p95 also increased about 4.4–4.5%. Operational/resource cost of the larger backlog was not measured |
| Final tested condition: gzip on, `acceptCount=4096` | 1,069 bookings, 899 normal sold-out outcomes, 1,500 confirmed seats | 32/2,000 system failures remain; queue-offer-to-worker p95 5,223.593 ms; Hikari acquire p95 941.810 ms. No stated objective to judge acceptability |

The worker count, Hikari pool size, and SQL/query behavior did not change. The experiment therefore provides no evidence for tuning those settings. The high watermarks (`Executor active=200`, queue=1,799; Hikari active=30, waiting=170) are saturation observations, not standalone causal proof. No server CPU/GC or DB-side resource evidence is included.

## Decision

**NEEDS_MORE_EVIDENCE** for production readiness, capacity, or an overall reliability decision. Within this exact 2,000-VU closed-workload setup, the evidence supports gzip as a way to reduce the observed large-response write wait and supports a larger listen backlog as a way to remove the observed reset/overflow condition. It does not show that the remaining 1.6% system-failure rate or multi-second queue waits meet user needs, because no SLO, production arrival profile, or end-to-end latency objective is provided. The test also does not justify increasing the DB pool or changing queries.

This decision is scoped to the supplied benchmark and evidence package. A developer can retain gzip and `acceptCount=4096` as candidate settings for further validation, but this review cannot mark them as meeting an unstated service objective.

## Next Steps

1. **State the acceptance objective and workload.** Have the service owner define the eligible user journey, availability/error and end-to-end latency objectives, evaluation window, and production load shape. The current evidence supplies no target, and no percentage or backend latency threshold should be invented.

2. **Attribute the remaining failures before tuning the DB pool.** Repeat the final configuration (`gzip=true`, `acceptCount=4096`, 200 workers, Hikari max 30) with the same 2,000-user/1,500-seat journey and capture request-correlated raw timestamps for every failed journey: client start/end and status, accept/queue/worker times, Hikari borrow/return, JDBC, response write, and server outcome. Record run duration, build/environment, host limits, and generator CPU/RSS. The primary change is request-level correlation capture; keep server settings and workload fixed. The measurement goal is to classify every failure and reconcile client outcome with server status. Apply the owner-defined objective once available; until then the result has no SLO pass condition. Stop pool-size changes until this trace shows whether acquisition wait is implicated in a material share of failed journeys and the DB's safe concurrency is known.

3. **If the objective is a capacity claim, run a separate arrival-rate ramp.** Use a production-derived offered rate and duration, retain the candidate settings, and record started/completed/dropped iterations plus server, DB, and generator saturation. Do not infer sustained RPS or 4,000–5,000-VU capacity from this closed-VU test. Stop at the first owner-defined SLO miss or data-integrity failure.
