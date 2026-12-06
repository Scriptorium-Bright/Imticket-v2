# P2 실행 기록: Performance Review Skill 구현

실행일: 2026-12-06  
상태: 완료

## 구현 내용

- SkillKit의 `python3 scripts/new_skill.py performance-review` 생성기를 사용해 저장소 필수 구조를 만들었다.
- `skills/performance-review/SKILL.md`에 목적, 사용 조건, 입력 범위, 리뷰 순서, 출력 형식, 품질·실패 처리와 금지사항을 작성했다.
- 상세 판단 기준을 실험 유효성, 지표, SLO, 병목 분석, 의사결정, helper 입력 schema Reference로 분리했다.
- 예시에는 합성 자료임을 표시했다. 평가 입력 E01–E10과 기대 판단은 별도 폴더로 분리했다.
- README 3종(Korean, English, skill index)에 Skill을 추가했다.

## 확인한 설계 원칙

- Google SRE, USE, RED, k6, Prometheus 문서의 관측·판단 방법을 참고했고, 프로젝트에서 선택한 SLO 숫자를 보편 기준으로 쓰지 않도록 했다.
- 원시 요청 데이터가 없으면 run-level p95를 event SLI로 바꾸지 않는다. 서로 다른 run p95를 통합하거나 독립 구간 p95를 합산하지 않는다.
- 관측, 가설, 검증된 원인을 구분하고, 원인이 확인되지 않은 경우 NEEDS_MORE_EVIDENCE를 허용한다.
- 실제 사용자 전달과 Provider/Gateway 수락, 성능 SLO와 정합성 불변조건, 관측된 개선과 인과관계를 구분한다.

## 산출물 및 검증

- 진입점: `skills/performance-review/SKILL.md`
- Reference: `skills/performance-review/references/`
- 합성 예시: `skills/performance-review/examples/`
- 케이스별 입력·기대 판단: `skills/performance-review/evals/`
- 구조 검증: `python3 scripts/validate_skill.py` — 전체 12개 Skill 통과.

P4 행동 평가 결과는 이 문서 작성 시 별도 분석 단계에 있다. 구조 검증은 Skill의 실제 판단 품질을 증명하지 않는다.
