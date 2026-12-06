# A 기준선 프롬프트

각 실행은 별도 Codex task로 만들었다. 바뀌는 부분은 케이스별 입력 및 결과 경로뿐이다.

```text
Run one independent baseline performance review. Read only <case-input.md> as case input; do not inspect any evals/expected files. Use a generic review: summarize experiment validity, SLO status only if targets exist, evidence-backed findings, trade-offs, decision, and minimal next steps. Do not browse or modify project files. Save your complete review to <output.md>, then return the saved path and a short status.
```

A arm에는 Performance Review Skill이나 Python 검증 스크립트 사용을 안내하지 않았다. 결과 경로와 실행은 `results/A-baseline/`에 보존한다. Prompt에는 기대 판단 문구를 넣지 않았다.
