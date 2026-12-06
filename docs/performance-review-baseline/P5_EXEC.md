# P5 실행 기록: 실제 ImTicket 실험 적용

실행일: 2026-12-06  
상태: 실제 보고서에 Performance Review Skill 적용 완료. 독립 블라인드가 아닌 회고적 적용.

## 입력 및 실행

- 실제 프로젝트 자료: `docs/results/04_세_병목_최종_확인.md` (ImTicket-v2)
- 실행 범위: `ballad-high / reselection / 2,000 VU`, 1,500석, 2026-10-19 본 측정 6회. P1 E01–E10 평가 입력이나 Skill 예시에 포함되지 않은 실행 자료다.
- 원본 문서 SHA-256과 입력 경계는 `P5_SOURCE.md`에 기록했다.
- 원본 보고서가 run-level 수치와 저자의 기존 결론을 포함한다. 따라서 P5 결과는 블라인드·독립 재현이 아니라, Skill이 기존 보고서를 사용해 근거, SLO 부재, 병목 검증 수준과 적용 범위를 재구성하는지 확인한 것이다.
- 보고서가 참조하는 원시 CSV/JSON은 현재 checkout에서 복구할 수 없었다. 보고서 수치를 run-level summary JSON으로 구조화해 제공했으며, 원시 샘플로 표시하지 않았다.
- 별도 Codex task에서 `SKILL.md`, 관련 Reference, Python helper를 사용했고, 결과는 `results/P5/review.md`, helper 산출물은 `results/P5/helper-output.json`에 저장했다.

## 핵심 결과

- 여섯 실행의 Journey 결과 수와 시작/종료 수 등 12개 숫자 대사는 helper에서 모두 일치했다.
- 입력에 목표 SLO가 없어 `NO TARGET`/`NOT EVALUABLE`로 판정했고, 임의 latency 기준을 적용하지 않았다.
- gzip 조건에서 보고된 sampled socket-write p95가 다중 초에서 0 ms로 바뀐 관측과, 같은 Worker의 socket 대기/후속 queue 체류 trace를 별도 범위로 다뤘다.
- `acceptCount` 100→4,096의 두 비교에서 client reset/listen overflow 감소와 잔존 timeout 및 queue wait 증가를 같이 보고했다.
- Hikari 대기는 한 요청/Worker 사례에서 직접 보고된 전파 경로와 전체 실패 중 비중 미확인을 구분했다.
- 원인 검토는 원 보고서의 trace 설명에 근거한다. 원시 trace가 제공되지 않아 이번 적용에서 독립적으로 재계산·재검증하지 못했다.
- `NEEDS_MORE_EVIDENCE`는 운영 준비도·용량에 대한 결정이다. Gzip/backlog를 해당 시나리오의 후속 후보로 남겼고, 전체 테스트의 통과로 확대하지 않았다.

## 한계

- 원 보고서가 결론을 공개하므로 모델이 처음 발견한 것인지 평가할 수 없다.
- 1회/조건 수준의 일부 대조, report-level aggregates, 일부 표본 계측이라는 실험 한계를 그대로 보존했다.
- P5 Codex task의 recorded wall duration은 282.513초다. 이는 리뷰 작성 task 전체 경과시간이며 순수 추론시간이 아니다. 모델 ID/version과 token usage는 task tool에서 제공되지 않았다.
- P5는 전체 Skill 품질이나 실제 운영 적합성을 증명하지 않는다.
