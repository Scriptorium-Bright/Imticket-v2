# P1 실행 기록: 평가 데이터와 미적용 기준선

실행일: 2026-12-06 (Asia/Seoul)  
상태: E01–E10 입력·기대 판단·채점 기준 고정, A 기준선 30/30 출력 수집 및 사후 채점 완료. 채점 기준의 세부 분모는 케이스별로 달라 한계에 기록한다.

## 평가 데이터와 기준

- 중립 입력 E01–E10은 `skills/performance-review/evals/datasets/`에 둔다. 각 입력은 Markdown이며, P4 실행에 쓰는 구조화 JSON 보조 자료도 같은 이름의 `.json`으로 둔다.
- 기대 finding·SLO 판정·근거·허용 Decision은 `skills/performance-review/evals/expected/`에 별도 보관한다. 입력 문서에 정답 결론을 노출하지 않는다.
- 채점 기준은 `skills/performance-review/evals/checklist.md`에 있으며, 실행 결과를 본 뒤 목표 점수나 허용오차를 바꾸지 않는다.
- 원본 프로젝트 출처 SHA-256은 `source-manifest.tsv`, P4 입력 해시는 `input-hashes.tsv`에 기록한다.
- E07은 감사 수량 불일치와 `seatViolations=0`을 함께 보존한다. 데이터 대사 문제를 좌석 중복 판매로 바꾸어 표현하지 않는다.

## A 기준선 실행

- 일반 리뷰 arm A를 E01–E10 각각 3회, 총 30개의 새 Codex task로 실행했다. 각 task에는 해당 Markdown 입력 경로와 정답 파일을 열지 말라는 지침만 제공했다. Skill 또는 Python helper의 사용 지침은 주지 않았다.
- 각 리뷰 원문은 `results/A-baseline/A-E##-r##.md`에 보존했다. 출력 SHA-256은 `results/A-baseline-output-hashes.tsv`에 기록한다.
- task 생성 도구는 각 task를 독립 실행으로 시작했으며 현재 대화의 기대 자료를 task prompt로 전달하지 않았다. 평가 입력 외 저장소를 검색하지 말라고 지시했다. 다만 저장소 파일시스템 접근이 OS 수준에서 차단됐는지는 보장되지 않으므로 완전한 보안 격리·블라인드 실험으로 주장하지 않는다.
- tool은 생성 시점에 동일한 현재 모델 설정을 상속하도록 사용했다. 정확한 모델 ID/버전과 per-run token·실행시간 telemetry는 tool 출력에서 제공되지 않아 `Not measured`다. 새 task 생성부터 저장 완료까지의 개별 실행시간도 재구성하지 않는다.
- 30개 결과를 수집했고, 10개 독립 채점 기록에서 120개 출력(A baseline 30 + P4 A/B/C 90)을 평가했다. 원문 결과는 수정하거나 제외하지 않는다. 점수 분모의 케이스 간 차이와 C 도구 출력 증거의 누락은 P4 기록에서 별도 설명한다.
- P1 baseline 세션별 시간은 종료 시 telemetry를 저장하지 않아 복원하지 않았다. token usage와 정확한 모델 ID/version도 제공되지 않았다.

## P1 결과 및 해석

- 결과물과 10개 케이스 채점 기록은 `results/`에 보존했다. P1 baseline은 Markdown 입력만 제공했고, P4 비교 arms에는 같은 Markdown과 JSON sidecar를 함께 제공했다. 따라서 P1과 P4 A를 통제된 전후 비교로 취급하지 않는다.
- 별도 grader가 각 케이스의 기대 판단·근거와 대조해 누락, 오탐, 수치, 근거, 결정 선택을 기록했다. 케이스별 채점 단위가 완전히 동일하지 않아 pooled accuracy는 탐색적이다. 상세 점수는 `P4_EXEC.md`와 `results/grades/`를 참조한다.
- A baseline 30회 종료 당시 task timing metadata를 기록하지 못했다. 토큰 수와 정확한 모델 버전도 확인할 수 없다.
