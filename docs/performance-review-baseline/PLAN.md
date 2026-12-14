# Performance Review Skill: P0–P6 계획

작성일: 2026-12-06  
저장소: SkillKit  
범위: 성능 리뷰 Skill, 결정론적 검증 스크립트, 평가와 문서화

## 목표

k6 부하 결과, 애플리케이션·시스템 메트릭, SLI/SLO, 실험 설정, 코드 변경, 로그와 DB 증거를 함께 읽고, 관측 사실과 원인 가설을 구분하는 재사용 Skill을 만든다. ImTicket-v2 자료는 학습·평가의 출처로 쓰되, 구체적인 목표값과 구현 판단을 다른 서비스에 일반화하지 않는다.

## Phase 계획 및 종료 조건

| Phase | 목표 | 산출물 | 종료 조건 | 현재 상태 |
|---|---|---|---|---|
| P0 | SkillKit 규칙, 기존 비교 실험, 공식 자료와 ImTicket 실험 기록 조사 | P0_EXEC.md, 이 계획 | 출처를 확인할 수 있는 조사 결과와 범위 제한이 기록됨 | 완료 |
| P1 | 평가 입력 10개와 기대 판단을 분리하고, 채점 기준을 고정한 뒤 Skill 미적용 기준선 측정 | skills/performance-review/evals/datasets, evals/expected, evals/checklist.md, methodology.md, A 기준선 결과 | 실제 입력·출처·기대 판단이 구분되고, A 실행 결과를 보존함 | 완료: A 30/30 보존·채점. 세부 분모/블라인드 한계 기록 |
| P2 | 범용 Performance Review Skill 작성 | skills/performance-review/SKILL.md, references, examples | SkillKit 필수 섹션·예시·체크리스트를 채우고 부분 입력과 불확실성을 처리함 | 완료: P4 관찰 기반 helper provenance 규칙을 추가 |
| P3 | 반복적인 정량 검증만 Python으로 분리 | skills/performance-review/scripts 및 결정론적 테스트 | 지원 형식·계산·오류 동작이 테스트되고 누락 데이터를 추정하지 않음 | 완료: helper와 11개 unit test, 10 fixture replay |
| P4 | 동일 모델·입력·도구 조건의 A/B/C 비교 | experiments 결과와 analysis.md | 세 방식의 반복 결과, 오류, 타당한 복수 판단과 미측정 항목을 보고함 | 실행 완료: 90회+P1 30회, 탐색 평가. exact model/version 및 OS 격리 미확인 |
| P5 | 평가 학습·홀드아웃에 쓰지 않은 실제 ImTicket 실험에 적용 | P5 실행 기록 및 기존 수동 분석과의 비교 | 원본 근거를 추적한 실제 리뷰 1건을 보존함. 독립 사례가 없으면 미실행으로 기록함 | 완료: 실제 보고서 적용. retrospective, 원시 CSV/JSON 없음 |
| P6 | 재현 방법과 한계를 정리하고 저장소 검증 | README.md, 최종 분석·실행 기록 | SkillKit 구조 검증, 스크립트 테스트, 수동 품질 리뷰, 한계·미측정 항목 기록 완료 | 완료: 검증·문서·hash audit 통과 |

### P0 — 사전 조사

- SkillKit의 AGENTS.md, 예제 Skill, 생성·검증 스크립트와 이전 수동 비교 실험을 확인한다.
- Google SRE, Brendan Gregg, Grafana, k6, Prometheus의 공식 문서를 읽는다.
- ImTicket-v2의 네트워크·좌석 조회, 대기열, HikariCP, 잠금·쓰기 경로, 알림 Queue·Consumer, Outbox, 통합 SLO 결과를 원본 보고서와 계산 스크립트에서 확인한다.
- 사례를 실제 관측과 한계까지 함께 기록하고, 원인을 자료만으로 확정하지 않는다.

### P1 — 평가 세트와 기준선

- 중립 ID E01–E10을 사용한다. 입력 문서에서는 기존 판정 문구·기대 결정·파일 이름에 포함된 결론을 제거한다.
- 학습용 예시와 평가 데이터는 서로 다른 실행 묶음으로 분리한다. 같은 실행 ID나 동일 원시 자료를 양쪽에 재사용하지 않는다.
- 원본 파일의 상대 경로와 SHA-256을 출처 장부에 보존한다. 평가 입력에는 필요한 최소 수치와 조건만 추출하고, 계정·토큰·실제 수신자·이벤트 식별자는 제거한다.
- 각 케이스 기대 결과에는 탐지해야 할 finding, SLO 판정, 근거 위치, 허용 가능한 Decision 집합과 허용 이유를 기록한다. E07은 계측된 정합성 대사 실패와 좌석 중복 판매를 구분한다.
- 채점 기준과 허용 판정은 첫 기준선 실행 전에 고정한다. 수치 지표의 허용 오차는 원본 정밀도와 출력 반올림 자릿수에서 산출한다.
- A 기준선은 케이스별 새 대화에서 동일한 일반 리뷰 요청으로 3회 수행한다. 모델 식별자와 실행 환경을 기록한다. 출력이 달라지면 수정하지 않고 각각 보존한다.

### P2 — Skill 작성

- SkillKit의 skills/performance-review/에 새 Skill을 만든다. 저장소 생성기를 사용하고 필수 섹션과 한국어·영어 인덱스를 함께 관리한다.
- Skill 본문에는 목적, 적용 조건, 필수·선택 입력, 핵심 리뷰 흐름, 기본 출력 구조, 품질 기준, 실패 처리와 금지 사항을 둔다.
- 조건별 세부 규칙은 experiment-validity, performance-metrics, slo-evaluation, bottleneck-analysis, decision-criteria Reference로 나눈다. 현재 분석에 필요한 Reference만 읽도록 Skill에서 안내한다.
- examples는 평가 케이스와 다른 실행 또는 명시적으로 합성한 소형 자료에서 만든다. 합성 자료는 실제 관측처럼 표현하지 않는다.
- SLO 부재·입력 누락 시 결과와 미판정 항목을 나눈다. 결정 선택은 개발자에게 남긴다.

### P3 — Python 검증 스크립트

- P1에서 고정된 입력 형식을 보고 지원 범위를 결정한다. 우선 JSON·CSV 계측, k6 Point JSONL, SLO 설정, Prometheus classic histogram 텍스트 중 실제 필요한 형식을 검토한다.
- 원시 표본이 있으면 백분위수·SLI 분자/분모·오류 예산을 계산하고, 비교 설정·대사·누락·히스토그램 일관성을 점검한다.
- 실행별 p95의 중앙값은 실행별 지표 요약으로만 표기한다. 여러 실행의 통합 p95로 합치지 않는다. 서로 다른 단계 p95를 합쳐 E2E로 만들지 않는다.
- 기존 ImTicket 도구의 프로젝트 결합 동작은 그대로 복사하지 않고 입력 해석과 계산만 참고한다. 임의 보정이나 원인 판정은 구현하지 않는다.
- 의존성 없는 Python과 명시적인 필드·단위 검증을 우선한다. 샘플 JSON·CSV·Prometheus fixture로 결정론적 단위 테스트를 작성한다.

### P4 — 비교 평가

- 세 Arm은 A 일반 요청, B Skill 포함, C Skill과 검증 스크립트 사용으로 고정한다.
- 동일 모델 버전, 케이스 입력, 기초 사용자 요청, 허용 도구, 새 실행 세션을 사용한다. 순서는 무작위화하거나 교차 배치해 실행 순서 영향을 줄인다.
- 케이스·Arm별 3회 반복을 초기 설계로 둔다. 관측 변동성이 크더라도 임의로 기준을 바꾸지 않고 한계를 보고한다.
- A/B/C 전부를 같은 평가 기간과 모델에서 재실행한다. P1 기준선은 별도 사전 결과로 보존하고, 조건이 맞지 않으면 P4 직접 비교에 합치지 않는다.
- 기대 답안은 평가 실행의 입력·도구 경로에서 숨긴다. 실행 환경이 분리를 보장하지 못하면 그 블라인드 한계를 기록한다.
- Finding Recall·Precision, SLO Accuracy, Calculation Accuracy, Evidence Accuracy, Decision Accuracy, Unsupported Claims를 사전 정의한 분모로 계산한다. token과 시간은 실제 사용량 계측이 제공될 때만 기록한다.
- 단일 기대 문구 일치보다 근거가 맞고 정당화 가능한 Decision 집합에 드는지를 채점한다. 임의의 성공 점수 목표는 두지 않는다.

### P5 — 실제 프로젝트 적용

- E01–E10과 Skill 예시에 쓰이지 않은 실제 실험 자료를 선정한다.
- 기존 보고서와 원시 자료를 확인한 뒤 Skill 리뷰를 작성하고, 기존 결론·측정 범위·원인 검증 수준과 비교한다.
- Gateway 수락을 실제 전달로, 단일 실행 차이를 일반적인 인과로 확대하지 않는다.
- 별도 자료가 없거나 기존 결론을 가린 검토가 불가능하면 제한 사항을 기록하고 완료로 표시하지 않는다.

### P6 — 마무리

- 사용자 또는 운영자가 재현할 수 있는 입력·실행·채점 방법과 파일 목록을 README에 기록한다.
- scripts/validate_skill.py를 실행하고, 추가한 Python 테스트와 수동 체크리스트를 수행한다.
- 오탐·누락·근거 불일치·입력 미지원·판정 차이와 token·시간 계측 가능 범위를 공개한다.
- 어떤 품질 목표도 사전 기준으로 임의 설정하지 않는다. 실제 결과와 제한을 보고 종료 여부를 판단한다.
- SkillKit AGENTS.md가 요구하는 변경 파일 인덱스, commit, push는 유효성 검증이 통과한 후 수행한다.

## 평가 케이스 후보와 자료 분할 원칙

이 매핑은 P1에서 실행·파일 단위로 확정한다. 아래 자료의 결론을 입력 문서에 그대로 싣지 않는다. 동일한 원본 실행을 Skill 예시와 평가 입력에 중복하지 않는다.

| Case | 확인 능력 | P0에서 확인한 후보 출처 |
|---|---|---|
| E01 | 환경·부하 경로가 다른 전후 비교를 인과 개선으로 주장하지 않음 | ImTicket P6 최초 피크와 복원 피크 설정 기록 |
| E02 | Hikari Pending 감소와 DB 잠금·트랜잭션 비용의 trade-off | 풀 30·45·60 반복 비교 |
| E03 | Queue 분리로 확정 알림 지연만 개선된 경우의 범위 한정 | 공유 Queue와 확정·대량 분리 Queue 결과 |
| E04 | Consumer 증가 시 대량 처리와 예매 지연의 trade-off | 대량 Email consumer 2개와 3개 비교 |
| E05 | Outbox 완료 저장 개선과 E2E 악화 구분 | 건별 완료 저장과 배치 완료 저장 비교 |
| E06 | 오류가 줄어도 응답 지연 SLO는 별도로 판정 | P6 X=100 피크의 0 오류·SLO 미달 결과 |
| E07 | 실제 감사 자료의 정합성 실패를 찾아 원인 범위를 정확히 표현 | P6 X=200의 integrityPassed=false, UNKNOWN, 수량 차이, seatViolations=0 |
| E08 | 원인 자료 부족 시 NEEDS_MORE_EVIDENCE 선택 | 좌석 쓰기 후보 실행과 공개 네트워크 timeout 진단 |
| E09 | 해당 정상 조건의 모든 필수 SLO와 정합성 충족 시 종료 | P6 정상 부하 반복 및 병렬 인앱 검증 |
| E10 | percentile을 잘못 평균·합산한 성능 주장을 검출 | Outbox 단계별 p95와 E2E 원시 결과 |

E07의 원자료는 시스템상 데이터 불일치를 보고한 감사 결과다. 이 사례에 좌석 중복 판매가 있었다고 표현하지 않는다. 최종 세트에서 실제 불일치 입력을 안전하게 공개할 수 없으면, ImTicket의 실제 JSON 구조에서 파생한 제한된 합성 오류를 사용하고 합성 조작임을 데이터 설명에 밝힌다.

## 산출물 경로

- Skill: skills/performance-review/
- Phase 계획 및 실행 기록: experiments/performance-review-baseline/
- A/B/C 출력, 점수 및 분석: experiments/performance-review-baseline/results/
- 공식 자료 해석과 채점 방법: experiments/performance-review-baseline/methodology.md
- 평가 입력 및 분리된 기대 판단: skills/performance-review/evals/datasets/, skills/performance-review/evals/expected/

현재 P0–P5는 실제 실행 기록이 있다. P4는 통제·채점 한계가 있어 탐색 평가로만 분류한다. P0–P6 실행 기록과 검증, AGENTS.md가 요구한 저장소 commit/push까지 완료했다.
