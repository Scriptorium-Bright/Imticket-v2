# imticket-v2 — Notification Phase 실행·기록 규칙

> 저장소 루트의 `AGENTS.md`에 넣을 내용입니다. 이미 파일이 존재하면 **기존 규칙을 보존하고 본 절을 병합**하세요.

## Notification 업무를 받을 때 반드시 실행

1. 사용자가 `P0 진행`, `P1 구현`, ..., `P6 완료` 또는 알림 Phase의 코드 변경을 지시하면 **해당 `docs/notification/Px.md`를 전부 읽습니다.** 그 문서의 TC, Gate, 명세를 기준으로 작업합니다.
2. 작업 시작 전에 `python3 docs/notification/scripts/phase_docs.py start Px`를 실행해 `docs/notification/Px_Exec.md`를 생성/시작합니다. 이미 있는 기록은 절대 덮어쓰지 않습니다.
3. 구현하기 전 `Px_Exec.md`에 해당 작업의 목적·기존 상태·선택 이유를 기록합니다. **각 의미 있는 코드 변경 및 검증 작업이 끝난 즉시** `phase_docs.py record`를 실행해 실제 변경 파일·명령·관측 결과·남은 위험을 누적합니다.
4. 실제로 실행하지 않은 테스트/실험은 `미실행`, 실행에 실패했다면 `실패`, 증거가 없으면 `미확인`이라고 씁니다. 임의 측정 수치·성공률·코드 경로를 만들지 않습니다.
5. `Px.md`의 Gate 체크리스트에 있는 항목을 구현 결과와 교차 검증합니다. `python3 docs/notification/scripts/phase_docs.py check Px`의 출력 및 미충족 사유를 `Px_Exec.md`에 남깁니다.
6. 코드 변경과 기록 문서 변경은 같은 작업 단위/커밋에 포함합니다. 사용자의 승인 없이 GitHub 원격 저장소를 변경하지 않습니다.
7. 오류를 수정하면 이전 실패 기록을 삭제하지 말고 **새 해결 기록을 추가**합니다.
8. 다른 Phase로 넘어갈 경우 기존 Phase를 `완료`, `부분 완료`, `보류` 중 근거에 맞춰 정리합니다.

## 자동 기록 호출 예시

```bash
python3 docs/notification/scripts/phase_docs.py start P0
python3 docs/notification/scripts/phase_docs.py record P0 \
  --title 'Email Queue 및 Binding 추가' \
  --reason '예약 확정 이벤트를 이메일 Consumer로 전달' \
  --changes 'src/main/.../RabbitConfig.java 등' \
  --mechanism 'publish → exchange → queue → consume 흐름과 트랜잭션 경계' \
  --reading 'RabbitConfig → Publisher → Consumer → 테스트 순서로 읽기' \
  --validation './gradlew test' \
  --result '실제 테스트 결과를 기입' \
  --evidence '테스트 로그/커밋 SHA/실험 결과 경로' \
  --next '남은 작업 또는 완료 Gate'
python3 docs/notification/scripts/phase_docs.py check P0
```

**주의:** 자동 파일 생성과 행 추가는 스크립트가 담당합니다. 위 인자의 구현·판단·테스트 내용은 작업을 수행한 에이전트가 실제 코드와 로그를 보고 작성해야 합니다.

## 실행 문서 작성 구조

`Px_Exec.md`는 반드시 다음 내용을 누적합니다: 작업 날짜와 상태, 문제·기존 동작, 선택한 구현과 대안, 수정된 코드/설정·주요 함수, 실행 명령과 환경, 원시 관측값과 대사, 해석·한계·향후 결정, 읽어야 할 코드 및 다음 실행 순서.

## 일반 규칙

- 코드가 기존 도메인 상태 전이와 호환되는지 통합 테스트로 확인.
- RabbitMQ/SMTP/SMS 외부 연동은 실제 성공·실패·응답 유실 조건을 구분하고 재현.
- 유출 가능한 이메일/전화번호/API 키/토큰은 로그·Exec·Git에 남기지 않음.
- 새 기술 도입 및 성능 개선 주장은 이전·이후 **동일 조건**의 기록이 있을 때만 확정.
