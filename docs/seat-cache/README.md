# 좌석 캐시 전략 비교와 장애 복구

기존 Phase 1 파일럿 V0~V4와 1,000석·1,500명 조건의 재측정(V0~V4, RR/RC 각 3회)이 완료됐다. 최신 재측정은 [통합 비교](P1_Rerun_1000_1500_Comparison.md)와 [V0](P1_Rerun_1000_1500_Exec.md), [V1](P1_Rerun_1000_1500_V1_Exec.md), [V2](P1_Rerun_1000_1500_V2_Exec.md), [V3](P1_Rerun_1000_1500_V3_Exec.md), [V4](P1_Rerun_1000_1500_V4_Exec.md) 실행 기록을 따른다. 이전 조건의 [기존 비교](P1_Comparison.md)는 별도 보존했다. 다음 작업은 장애 내성·복구 검증이다.

## 읽는 순서

1. [Phase 0 Plan](P0_Plan.md)에서 가설, 조사 범위와 완료 기준을 확인한다.
2. [현재 시스템](system.md)에서 Nginx → Queue Redis → 좌석 조회 → 선점 → 결제/만료 → Outbox 순으로 소스와 쓰기를 따라간다.
3. [설계 후보와 불변식](strategy.md)에서 캐시로 복제할 데이터와 확정 판매에 필요한 조건을 확인한다.
4. [V0 Plan](P1_V0_Plan.md)에서 한 회차 재현, 다회차 계측, 성능 비교와 대사 기준을 확인한다.
5. [장애·복구 계획](recovery.md)과 [공식 레퍼런스](references.md)에서 각 실패 경계와 복구 방법을 확인한다.
6. [Phase 0 Exec](P0_Exec.md)에서 실제 조사와 미확인 항목을 확인한다.
7. [기존 V0](P1_V0_Exec.md), [기존 V1](P1_V1_Exec.md), [기존 V2](P1_V2_Exec.md), [기존 V3](P1_V3_Exec.md), [기존 V4](P1_V4_Exec.md) 실행 기록에서 이전 조건의 결과를 확인한다.
8. [1,000석·1,500명 재측정 Plan](P1_Rerun_1000_1500_Plan.md), [V0 baseline Exec](P1_Rerun_1000_1500_Exec.md), [V1 Cache-Aside Exec](P1_Rerun_1000_1500_V1_Exec.md), [V2 Write-Through Exec](P1_Rerun_1000_1500_V2_Exec.md), [V3 Write-Back Exec](P1_Rerun_1000_1500_V3_Exec.md), [V4 Coalescing Exec](P1_Rerun_1000_1500_V4_Exec.md), [재측정 비교](P1_Rerun_1000_1500_Comparison.md)에서 새 조건 결과를 확인한다.

## Phase별 구현과 검증

| Phase | 작업 순서와 산출물 | 다음 Phase 진행 조건 |
| --- | --- | --- |
| 0 분석·설계 | 소스/설정 → 계측 현황 → 가설·불변식·비교·복구 계획 | 분석 문서와 V0 조건 검토 |
| 1 성능 | 완료: V0~V4 RR/RC 각각 3회, V3/V4 drain 및 좌석 DB 대사 | 다음: 통합 재측정 결과 고정, 오류·미완료 선점 반영 |
| 2 정합성 | 진행: 무장애 계약, 경합, 멱등 재시도, 만료·늦은 승인, worker 순서 역전, cache convergence | 위반과 증거 누락을 전략별로 명시. 안전 조건 미달 후보 보류 |
| 3 장애 주입 | 다음: 격리 환경과 F01–F13 적용성 검토 → 실제 코드 경계 및 프로세스·저장소 장애 | 실제 장애 경계·손실·중단·데이터 상태를 확인하고 복구 가능한 대상을 정함 |
| 4 복구 | 계획: R1 로그, R2 DB rebuild, R3 선별, R4 fail-closed를 동일 장애 데이터에 적용 | 목표와 실제 RPO/RTO를 분리하고 안전한 서비스 재개 및 재대사 확인 |
| 5 선정 | 계획: 지연·처리량·확장, 읽기·쓰기/storage, 자원, 정합성·복구·가용성, 운영 비용 비교 | 필수 업무 불변식을 실제 근거로 확인. 검증 불가 항목은 통과로 보지 않음 |

## 기록 방식

각 Phase를 시작하기 전 `P<n>_Plan.md`의 가설, 후보, 통제 변수, 검증과 Gate를 작성한다. `P<n>_Exec.md`에 기준 commit·시작 범위를 기록한 뒤, 의미 있는 변경이나 검증마다 코드·이유·경계·명령·환경·원시 자료·수치·실패·해석·다음 결정을 추가한다. Phase 1은 V0부터 변형 단위로 기록한다. 이전 실행이 실패했으면 새 실행으로 결과를 추가하고, 증거가 없는 항목은 미확인, 실행 대상이 아니면 N/A로 기록한다. 단계 종료 시 완료/부분 완료/보류와 사유를 남긴다. 현재 다음 단계의 상세 문서는 V0부터 준비했다.

## OCI 실험 재현

- 실험 루트는 OCI의 `/home/ubuntu/imticket-seat-cache-lab`이다. 앱은 기준 커밋과 변형별 변경을 담은 이미지를 별도 태그로 빌드한다. `imticket-seat-cache` Compose 프로젝트에서 [기본 실험 설정](lab/compose.override.yml)과 캐시를 쓰는 경우 [좌석 Redis 설정](lab/compose.cache.yml)을 적용한다.
- 앱의 `SEAT_CACHE_MODE` 및 이미지 태그를 선택해 같은 스택의 앱과 Nginx를 다시 생성한다. V0는 `OFF`, V1은 `CACHE_ASIDE`, V2는 `WRITE_THROUGH`, V3는 `WRITE_BACK`, V4는 `COALESCING`이다. 이전 실행은 V3/V4와 대응 기준선을 `READ COMMITTED`로 고정했다. 새 [1,000석·1,500명 재측정 Plan](P1_Rerun_1000_1500_Plan.md)에서는 코드를 두 격리 수준에 맞춰 실행하고 모든 V0~V4를 동일 조건으로 비교한다.
- `bash docs/seat-cache/lab/run-v0.sh journey-smoke`로 확인한 뒤 `bash docs/seat-cache/lab/run-v0.sh baseline 3 1`을 실행한다. 마지막 인자 `1`을 `5` 또는 `10`으로 바꾸면 총 VU를 유지하면서 공연에 균등 분배한다. 측정용 binary는 OCI에서 k6 1.6.1을 썼다.
- 1,000석·1,500명 재측정은 `bash docs/seat-cache/lab/run-rerun-1000-1500.sh OFF RR baseline 3`처럼 전략, 격리 수준, 실행 유형, 반복 횟수를 지정한다. 완료된 RR/RC 원자료 경로는 보존한다.
- `k6/results/<run_id>/`에 API·Prometheus·DB 대사를, `seat-cache-observations/<attempt>/`에 DB·Redis·디스크 샘플을 보관한다. [집계 스크립트](lab/summarize.py)는 k6와 외부 시계열을 시간·run ID로 연결한다. 외부 시계열을 함께 읽을 때는 `--observations-dir seat-cache-observations`를 사용한다.
