# P5 실제 프로젝트 적용 자료

- 원본 보고서: ImTicket-v2 `docs/results/04_세_병목_최종_확인.md`
- SHA-256: `dbf4d8330ab02caae45fa22146fff7e01a29d88b2e1627d61f56f56312743a25`
- 테스트: 2026-10-19, ballad-high / reselection, 2,000 VU, 본 측정 6회
- 평가셋 E01–E10, Skill 예시와 겹치는 원본 실행 ID가 없다.
- 원본 CSV/JSON은 이 checkout의 `performance-results/archives/열람본/아카이브.zip`에 복구 가능한 artifact로 포함되지 않았다. 보고서는 artifact index만 참조한다. 따라서 P5 JSON은 보고서에 게시된 run-level 요약을 수기로 구조화한 것이며 raw sample 분석으로 간주하지 않는다.
- 구조화 입력: `p5-structured-input.json`, SHA-256 `26abcdf2f8906a174a5c9f101674c6f42e36c45dcfd8c46af0a6694ac45ca9d1`
- 해당 보고서는 원 저자의 분석과 결론을 포함한다. P5는 독립 블라인드 분석이 아니라 Skill이 사실·근거 범위·가설/검증·제한을 일관되게 재구성하는지 보는 적용 기록이다.
- Python helper 출력은 run summary, 설정 차이, 비교 산술 및 Journey count reconciliation에만 쓴다. 원인 판정과 SLO는 입력 근거 및 목표 부재에 맞춰 사람이 검토한다.
