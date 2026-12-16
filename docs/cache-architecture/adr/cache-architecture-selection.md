# ADR · 좌석 캐시 아키텍처 선정

- Status: **Hold — hard gates unverified**
- Date: 2026-12-16

## Context

V0–V4의 1,000석·1,500명 부하 재측정은 RR/RC 각 3회 완료됐다. 이번 ADR은 성능만으로 캐시 아키텍처를 채택하지 않고, 원장 정합성, 장애 시 동작, 복구 및 운영 비용을 함께 평가해야 한다.

## Decision drivers

1. 중복 예매, 성공 후 유실, 추적 불가 결제, 해소되지 않는 정합성 위반은 0이어야 한다.
2. 실제 성능과 자원 감소가 복구·운영 복잡도 증가를 정당화해야 한다.
3. 확인하지 못한 fault cell은 pass로 간주할 수 없다.

## Considered alternatives

| Version | 성능 실험 | Fault/integrity gate |
|---|---|---|
| V0 No Cache | F06, F08 partition, 100ms/64 and 1000ms/200 delay, F10 test-provider reconciliation | HOLD: 200-GET delay stress returned 159–171 HTTP 503 per run with Hikari timeouts; DB map unavailable during partition; real PG, post-response/DB-commit crash and durable DB recovery unverified |
| V1 Cache-Aside | F01/F02/F06/F07/F08/F09/F10/F11 bounded probes; 200/200 valid maps in 3/3 1000ms/200 GET runs | HOLD: F11 covered Lua callback failure with 20-second TTL and DB booking rejection; stale-fill/multi-instance and app-crash races, booking writes under delay, Queue Redis data loss/failover, real PG and durable-storage boundaries remain |
| V2 Write-Through | F01/F02/F06/F07/F08/F09/F10/F11 bounded probes; 200/200 valid maps in 3/3 1000ms/200 GET runs; single pre-reserve reconciled 6/6 under 100ms and 1,000ms MySQL egress delay | HOLD: the booking-write probe had no concurrency and took 13.05–14.14s at 1,000ms delay; cache ordering/app-crash races, Queue Redis data loss/failover, real PG and durable-storage boundaries remain |
| V3 Write-Back | F01/F02/F03/F04/F05/F06/F07/F08/F09/F10/F11/F12 bounded probes; DB job replay/rollback passed | HOLD: F12 delayed duplicate ID-only replay converged 3/3, but status-bearing order, concurrent workers and uncertain commit remain; 171/200 client read timeouts at 60s in F08; real PG and durable-storage boundaries unverified |
| V4 Coalescing | Above bounded probes including F11/F12; RR deadlock 3회 재현 | HOLD: F12 delayed duplicate ID-only replay converged 3/3, but semantic order and worker concurrency remain; 171–172/200 client read timeouts at 60s; RR worker deadlock remains material; real PG and storage boundaries unverified |

## Experimental evidence

[성능 비교표](../comparison/performance-comparison.md)는 세 반복의 중앙값과 범위를 제시한다. F05 duplicate replay/ID ordering 및 controlled rollback/retry, F06 cold/warm burst, F08 seat Redis/MySQL/Queue Redis partition, 100ms/64와 1000ms/200 MySQL one-way egress delay, F09 keyspace-loss rebuild, F10 durable test-provider approval reconciliation, F11 post-commit cache-callback failure, F12 delayed duplicate transition-job replay를 제한 fixture에서 수행했다. F08 1000ms/200 GET에서 V0은 Hikari timeout/HTTP 503, V1/V2는 200/200, V3/V4는 60초 client read timeout을 각 3회 관측했다. DB-seat/job/qdisc safety와 delay 제거 후 recovery 200/200은 15/15였다. 별도 V2 single-request booking-write cell은 100ms/1,000ms delay에서 DB/idempotency/seat/map reconcile 6/6을 통과했지만, 1,000ms cell의 13.05–14.14초 요청시간과 무경합 조건은 workload capacity나 production SLO를 증명하지 않는다. F05/F12는 job schema에 상태 payload가 없어 semantic status reversal을 검증하지 못했다. F11은 20초 TTL의 Lua permission-error에 한정해 12/12에서 competing booking rejection과 TTL convergence를 확인했다. F12는 V3/V4 RC 각 3회에서 expiry→re-hold→confirmation 후 ID-only 중복 job을 replay해 6/6 convergence를 확인했지만 status/version payload, concurrent worker, batch crash/uncertain commit을 증명하지 않는다. F10은 승인 레코드가 외부 test provider에 남은 상태에서 앱이 첫 조회 응답 전 SIGKILL된 경우를 V0–V4 각 3회 재검증했으나, 실제 PG API, provider storage loss, `PAID` 응답 수신 후 local DB commit 전 crash는 증명하지 않는다. V4 RR worker deadlock은 SQL 1213으로 세 진단 반복에서 재현됐다.

## Decision

최종 아키텍처 선정을 보류한다. V0 동작을 실험 기준으로 유지하되 신뢰성 인증 또는 본 프로젝트의 최종 채택으로 표현하지 않는다. 현재 모든 후보의 hard gate가 `HOLD / Unverified`이므로 숫자 점수, sensitivity 순위와 Pareto winner를 발행하지 않는다. [현재 평가](../comparison/quality-attribute-evaluation.md), [sensitivity](../comparison/sensitivity-analysis.md), [Pareto](../comparison/pareto-analysis.md)는 이 보류를 근거와 함께 기록한다.

## Consequences and residual risks

- 현재 수치로는 V1/V2가 DB row-read 감소를, V3/V4가 DB update 감소를 보였으나, 전체 자원 효율성·서비스 가용성·복구 증거가 부족하다. F06/F09는 각각 50석 fixture의 burst와 살아 있는 MySQL 기반 cache rebuild에 한정된다.
- V3/V4는 projection worker와 job 상태가 추가되어 장애 표면이 커진다. V4 RR batch 실패는 unresolved risk로 남는다.
- shared-host I/O 귀속, 실제 PG contract, booking write를 포함한 지속 MySQL delay/pool behavior, Queue Redis data-loss/failover, provider 응답 이후 app commit 경계, MySQL/Redis durable-storage loss와 status/version-bearing worker ordering은 아직 측정되지 않았다. F05/F12 duplicate replay와 F05 controlled SQL-failure rollback/retry는 확인했지만 concurrent worker, process crash/uncertain commit과 의미상 이전/최신 payload 거부는 미측정이다. F11 확인은 callback Lua permission error만 포함하며 app crash 전후 경계는 아니다. F10의 test-provider 응답 전 crash 통과는 그 이후 경계를 대체하지 않는다. F08의 200-GET read-only 결과는 V1/V2의 한정 반응과 V3/V4의 cold-read timeout을 보여주며, 전체 처리 용량을 보증하지 않는다.

## Reconsideration conditions

F05/F12 status-bearing semantic order and concurrent-worker/uncertain-commit cases, the F10 provider-response-received/DB-commit boundary and real PG contract, sustained/concurrent booking traffic under MySQL delay, Queue Redis memory-loss/failover, F13 workload-scale memory pressure, and required app/DB/Redis durable-storage boundaries remain. The V2 booking-write delay cell passed only with one request at a time. F11 callback-failure and F12 ID-only delayed replay passed only within their defined cells; F05 controlled SQL-failure rollback and F13 Redis policy probes have the same bounded status. App commit/uncertain-result boundaries need separate verification. Compare only versions whose hard gates have evidence, after workload and operating SLOs are defined. Re-run V4 RR after a separate deadlock fix while preserving the current evidence.

## References

- [P1 성능 비교](../comparison/performance-comparison.md)
- [평가 기준](../evaluation-criteria.md)
- [최종 권고 및 remaining work](../comparison/final-recommendation.md)
- [장애 모델](../fault-model.md)
