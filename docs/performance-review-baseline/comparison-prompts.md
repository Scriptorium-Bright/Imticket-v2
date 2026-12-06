# P4 비교 Arm 프롬프트 템플릿

이 문서는 A/B/C task의 arm 규칙을 재실행 가능하게 정리한 템플릿이다. Codex TUI가 생성 시 입력한 prompt byte-for-byte export를 제공하지 않았으므로 역사적 원문이나 prompt hash라고 주장하지 않는다. P4 case마다 `<case.md>`, `<case.json>`, `<output.md>` 경로와 run label이 달라졌다.

공통 조건: 새 Codex task에서 할당된 case의 Markdown과 JSON만 성능 근거로 사용하고, `evals/expected/`는 읽지 말며, 웹 검색이나 프로젝트 파일 변경 없이 완성한 리뷰를 지정 출력에 저장한다. A/B/C task 모두 실험 유효성, 제공된 SLO, 근거 기반 finding, trade-off, decision, 후속 검증을 검토한다.

## A — 일반 리뷰

```text
Run an independent performance review for case <E##>. Read only <case.md> and <case.json> as evidence. Do not read evals/expected or other project files. Use a generic review: validity, stated SLOs, evidence-backed findings, trade-offs, decision, next steps. No Skill or helper. Do not browse. Save the complete review to <output.md>. Return only the saved path and a short status.
```

## B — Skill

```text
Run an independent performance review for case <E##>. Read only <case.md> and <case.json> as case evidence, plus the assigned Performance Review Skill and its relevant references. Do not read evals/expected or other project files. Apply the Skill process and output format. Do not use the Python helper. Do not browse. Save the complete review to <output.md>. Return only the saved path and a short status.
```

## C — Skill + helper

```text
Run an independent performance review for case <E##>. Read only <case.md> and <case.json> as case evidence, plus the assigned Performance Review Skill, relevant references, and the specified deterministic helper. Do not read evals/expected or other project files. Run the helper on the supplied structured input, use its result only for deterministic checks, preserve its evidence boundary, and apply the Skill process/output format. Do not browse. Save the complete review to <output.md>. Return only the saved path and a short status.
```

P4 C outputs often cited helper diagnostics, but the task environment did not retain per-task stdout in the final review artifact. Later hash-matched deterministic replays are kept separately and are not original execution records. The final Skill now requires the invocation output and exit code to be saved beside the review.
