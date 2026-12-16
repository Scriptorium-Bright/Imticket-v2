# Quality Attribute Evaluation · current gate

## Decision rule

The precommitted [evaluation criteria](../evaluation-criteria.md) require all hard integrity gates to pass before weighted scoring. No architecture currently has sufficient evidence to establish all gates. “No violation observed in a bounded probe” is not a pass for untested crash, payment, storage or recovery boundaries. Accordingly, this report does not publish a weighted score.

## Gate status by version

| Version | Duplicate/oversell evidence | Successful booking recovery | PG approval reconciliation | Recovery-end consistency | Gate |
|---|---|---|---|---|---|
| V0 | Zero oversell in sampled normal-load snapshots; limited probes | F02/F07/F08 same-key behavior and F10 test-provider recovery passed 3/3; app crash after provider response remains untested | Durable lab provider reconciled 3/3; real PG contract and post-response/DB-commit boundary unverified | DB map unavailable during partition; app DB read recovered after reconnect | HOLD / Unverified |
| V1 | Zero oversell in sampled normal-load snapshots; F01/F08/F09/F11/F13 map/ledger checks passed in bounded fixtures | F02/F07/F08/F10 passed 3/3; F11 stale-map callback failure and competing-booking rejection passed 3/3 | Durable lab provider reconciled 3/3; real PG contract and post-response/DB-commit boundary unverified | F01/F08/F09/F11/F13 bounded recovery passed; stale-fill/multi-instance races and process crash before callback remain | HOLD / Unverified |
| V2 | Zero oversell in sampled normal-load snapshots; F01/F08/F09/F11/F13 map/ledger checks passed in bounded fixtures | F02/F07/F08/F10 passed 3/3; F11 stale-map callback failure and competing-booking rejection passed 3/3 | Durable lab provider reconciled 3/3; real PG contract and post-response/DB-commit boundary unverified | F01/F08/F09/F11 bounded recovery passed; cache write ordering, multi-instance races and process crash before callback remain | HOLD / Unverified |
| V3 | Zero oversell in sampled normal-load snapshots; F03/F04, F05/F12, F08, F10, F11 and F13 passed in bounded fixtures | Committed jobs recovered after app+Redis crash; F10 provider retry, F11 booking rejection and F12 current-ledger replay passed | Durable lab provider reconciled 3/3; real PG contract and post-response/DB-commit boundary unverified | F12 delayed duplicate replay converged 3/3; status-bearing stale-job rejection, concurrent worker, uncertain commit and MySQL storage loss remain | HOLD / Unverified |
| V4 | Zero oversell in sampled normal-load snapshots; F03/F04, F05/F12, F08, F10, F11 and F13 passed in bounded fixtures | Committed jobs recovered after app+Redis crash; F10 provider retry, F11 booking rejection and F12 current-ledger replay passed | Durable lab provider reconciled 3/3; real PG contract and post-response/DB-commit boundary unverified | F12 delayed duplicate replay converged 3/3; status-bearing ordering, concurrent worker, uncertain commit and MySQL storage loss remain; repeated RR worker deadlock remains | HOLD / Unverified |

No observed hard-gate violation has been established by the qualified runs summarized here. F11 verified one post-commit Lua callback-failure path and F12 verified delayed duplicate ID-only job replay against the current ledger; neither covers multi-instance stale fill or status/version-bearing stale-job rejection. The gates remain unverified because real PG behavior, app crash after the approval response and before DB commit, DB durable-storage recovery and broader duplicate-purchase races were not exercised. V4's SQL 1213 failures are material operational/recovery evidence, but the sampled runs did not establish permanent business-data corruption.

## Attribute evidence and score status

| Attribute | Evidence available | Missing evidence / decision |
|---|---|---|
| Integrity & consistency (25%) | Normal-load inventory snapshots; F01/F02/F03/F04/F05/F06/F07/F09/F10/F11/F12/F13 bounded reconciliations | Real PG ledger, app SIGKILL after approval response but before DB commit, payload-bearing stale worker/order races, durable DB recovery. **HOLD** |
| Fault tolerance (20%) | Process stop/restart, response loss, selected app/Redis crash, DB restart, fixed MySQL/Queue Redis partitions (30/30 integrity gates), 100ms and 1000ms MySQL egress delay (15/15 safety/recovery gates), F11 callback-failure/booking rejection (12/12), F12 delayed duplicate replay (6/6), controlled rollback/retry, F13 eviction/rejection (24/24) | The 200-GET stress observed V0 Hikari timeouts, V3/V4 client timeouts, and V1/V2 success only for a read-only 50-seat fixture. Booking writes, payload-bearing semantic order, uncertain commit and durable-storage loss remain open. Queue Redis data loss/failover and host OOM remain untested. **Partial only** |
| Performance (20%) | Three-repeat P1 RR/RC matrix, bounded F06 p95, F08 200-GET latency/error outcomes | P1 has timeout/system failures and V4 RR deadlocks; F08 latency injection is one-way and read-only. No absolute SLO. No quality score issued |
| Availability (10%) | Fail-closed/fallback observations; F08 stress reports per-version response success and recovery | No sustained-fault success ratio, booking workload under delay, or agreed availability target. V3/V4 client timeouts require a cold-read path investigation. **HOLD** |
| Recoverability (10%) | Cache rebuild, job replay, idempotent retries, automatic DB-read recovery, F10 test-provider reconciliation; probe durations | No service RTO target, DB volume restore, real PG reconciliation or R1–R4 full workflow. **HOLD** |
| Resource efficiency (10%) | MySQL global counter deltas, Redis hit ratios, F13 configured dataset-pressure counters | CPU/memory peak and service-attributed I/O/network per successful request. F13 is not host resource attribution. **No score** |
| Operability & maintainability (5%) | Architecture/code paths show added Redis, job table, worker and monitoring needs | No independent operational review or end-to-end recovery runbook drill. **Qualitative only** |

## Weighted result

The prescribed sum is `Σ(weight × attribute score) / 100`, but attribute scores may only be issued after the hard gates pass and the required evidence set is adequate. All five versions are currently `HOLD / Unverified`; there is no valid numeric total, winner, or exclusion ranking. Missing measurements are `N/A`, not zero.

V4 normal-load RR deadlocks (SQL 1213) remain an explicit unresolved failure mode; its separate low-contention F03/F04 recovery pass does not cancel that evidence. Under the 200-GET/1000ms F08 cell, V0 returned HTTP 503 after Hikari acquisition timeouts, V1/V2 returned valid maps, and V3/V4 hit 60-second client read timeouts while rows-read indicated repeated cold map scans. Delay removal restored all 15 recovery bursts. This is a bounded fault observation, not a workload-wide availability score. V3's 72–80 second projection drain and P1 latency trade-offs remain unscored.
