# P3 실행 기록: 결정론적 성능 증거 검증기

실행일: 2026-12-06  
상태: 구현 및 단위 검증 완료

## 범위

`skills/performance-review/scripts/performance_review.py`에 외부 의존성 없는 helper를 추가했다. 범용 k6/Grafana 가져오기 프레임워크를 만들지 않고, schema v1 JSON 또는 정규화된 raw-sample CSV 입력을 명시적으로 지원한다.

- JSON raw samples에서 nearest-rank p50/p95/p99, 최소·최대·개수를 계산한다.
- 보고된 run statistic과 원시 표본 계산을 구분한다.
- 선언된 latency SLO와 good/total 카운터 비율을 판정한다.
- 설정 차이와 before/candidate의 기술적 델타·비율을 출력하되 인과를 추론하지 않는다.
- count/event ID reconciliation의 누락·초과·중복, Prometheus classic histogram 누적 bucket의 유효성·상한, 보고 수치 대사를 확인한다.
- 입력 누락, 잘못된 schema/단위, NaN/Infinity를 추정·보정하지 않고 오류 또는 제한으로 보고한다.

실제 Prometheus 텍스트/Grafana export/native k6 JSON 형식 전체를 직접 ingest하지는 않는다. 필요한 필드를 schema v1로 준비해야 한다. 평가 자료는 대부분 run summary여서 원시 latency 분포나 운영 기간 Error Budget을 계산하지 않았다.

## 검증 결과

- `python3 -m unittest skills/performance-review/scripts/test_performance_review.py` — 11 tests passed.
- 10개 평가 sidecar를 helper로 다시 실행했다. E01–E06, E08–E09는 exit 0. E07은 의도된 reconciliation mismatch, E10은 의도된 reported-value mismatch가 있어 진단 결과와 함께 exit 1이다. 입력 오류 exit 2와는 구분된다.
- replay 출력과 SHA-256은 `results/P4/C/helper-replay/` 및 `helper-replay.tsv`에 보존했다. 이는 평가 종료 후 같은 체크인 코드·입력을 다시 실행한 replay이며, 각 후보 세션의 당시 stdout 원본으로 가장하지 않는다.

## 한계

이 helper는 수치 검증 도구이지 병목 원인 분석기나 SLO 목표 생성기가 아니다. 스키마에 없는 정보를 추정하지 않고, 결과를 채택할 설계 판단은 사람과 Skill 리뷰에 남긴다.
