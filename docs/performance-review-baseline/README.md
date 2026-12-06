# Performance Review Skill 검증 기록

이 문서는 `skills/performance-review/` Skill의 계획, 단계별 실행 기록, ImTicket-v2 출처, A/B/C 결과, 채점과 한계를 모은다. 평가 결과와 기준선은 원본 기록을 보존한 자료다. ImTicket-v2는 평가 자료일 뿐 Skill의 범용 판단 규칙이나 SLO 숫자의 기본값이 아니다.

이 자료는 SkillKit 저장소에서 수행한 작업을 Imticket-v2 저장소로 가져온 사본이다. 당시 Skill 구조 검증은 SkillKit의 `scripts/validate_skill.py`로 수행했으며, 그 저장소 전용 검증 스크립트는 이 저장소에 포함하지 않았다.

## 현재 저장소에서 재현하기

저장소 루트에서 Skill helper와 단위 테스트를 실행한다.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest skills/performance-review/scripts/test_performance_review.py
python3 -B skills/performance-review/scripts/performance_review.py skills/performance-review/evals/datasets/E01.json
```

평가 JSON 전체를 실행하려면 `skills/performance-review/evals/datasets/E##.json`을 같은 helper에 전달한다. E07은 데이터 대사 mismatch, E10은 보고된 값 mismatch가 fixture에 의도적으로 있으므로 exit 1이 진단과 함께 예상된다. 입력/schema 오류는 exit 2다. 두 expected mismatch를 0으로 수정하지 않는다.

## 자료 위치

- `PLAN.md`: 목표, 종료 기준, 실제 수행 상태
- `P0_EXEC.md`–`P6_EXEC.md`: 단계별 조사·실행·검증 기록
- `methodology.md`: 입력, 채점, 실행 통제와 평가 한계
- `comparison-prompts.md`: A/B/C arm 재실행용 정규화 프롬프트 템플릿. 역사적 prompt byte-for-byte 사본은 아님
- `P5_SOURCE.md`: P5 실제 ImTicket 문서 출처와 SHA-256
- `P4-tested-artifact-hashes.tsv`: P4/P5에서 사용한 Skill/helper revision과 최종 revision의 hash
- `results/A-baseline/`: P1 A 기준선 30개 리뷰와 hash manifest
- `results/P4/{A,B,C}/`: P4 비교 리뷰 90개
- `results/P4/duration-manifest.tsv`: P4 task wall duration 및 thread ID
- `results/P4/output-hashes.tsv`: P4 리뷰 출력 SHA-256
- `results/P4/C/helper-replay/`: P4 종료 뒤 재현 실행된 helper output. 당시 C 세션의 stdout 로그는 아님
- `results/grades/`: 10개 케이스별 independent-task 채점과 helper replay addendum, normalized score CSV
- `results/P5/`: held-out ImTicket review, 구조화 입력, helper output

## A/B/C 결과 다시 읽기

먼저 `P4_EXEC.md`에서 arm 차이, score 분모와 채점 한계를 확인한다. 원 채점 점수는 `results/grades/arm-summary-original-input-only.csv`, 120개 출력별 수치는 `scores-original-input-only.csv`에 있다. 이 표는 케이스별 채점 보고서의 단순 합이고, 모든 케이스에서 동일한 claim 수를 쓰지 않았다. C arm은 helper output이 원래 채점자가 허용한 evidence bundle에 없었던 점이 input-only Evidence 점수에 반영되어 있다. replay 보충은 별도 파일로 확인하며 원 채점표를 덮어쓰지 않는다.

P1 baseline과 P4 A는 입력 자료가 달라 Skill 적용 전후의 정식 비교로 사용할 수 없다. 직접 비교는 같은 P4 case의 A/B/C다. 그래도 정확한 모델 ID/version, token usage, task 생성 prompt hash는 도구가 제공하지 않아 완전한 model-controlled 재현은 아니다.

P5는 E01–E10과 별도의 실제 ImTicket 보고서로 Skill을 적용한 회고적 사례다. 보고서가 기존 결론과 숫자를 공개했고 참조 원시 CSV/JSON은 당시 checkout에 없었으므로 blind discovery나 원시 자료 재계산 성과로 주장하지 않는다.

## 평가 범위의 의도된 한계

- 새 Codex task를 독립 review 세션으로 사용했지만 expected 파일이 OS 수준으로 숨겨진 것은 아니다.
- 채점 10개는 같은 모델 도구의 별도 task이지, 여러 인간 평가자의 일치도 검증이 아니다.
- C replay는 재현된 helper 내용만 검증한다. 원래 task가 명령을 실행했는지, output/exit status를 보았는지 증명하지 않는다.
- Token 사용량과 정확한 model ID/version은 측정되지 않았다. P1 개별 elapsed time도 보존하지 않았다.
- P4 task wall time은 reasoning, file access, command execution과 output save를 함께 포함한다.
- 원본 skill/helper hash, output hash, grader report가 보존되어 있으나 P4 historical prompt text 자체는 verbatim으로 보존되지 않았다.
