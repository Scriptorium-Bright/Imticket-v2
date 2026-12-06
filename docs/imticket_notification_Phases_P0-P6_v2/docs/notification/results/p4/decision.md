# P4 Consumer 복구 판정

2026-12-05 · **완료** · 로컬 JVM과 MySQL 8.4, 전용 RabbitMQ 3.13, 테스트 HTTP Gateway·Mailpit에서 검증했다.

## 장애 시험

| 조건 | 관측 결과 | 증거 |
| --- | --- | --- |
| 수정 전 외부 요청 직전 SIGKILL | 재전달 후에도 DB `PROCESSING`, 외부 요청 0건 | [기준선](before-provider-old.json) |
| 수정 후 같은 지점 SIGKILL | 재전달 및 Lease 회수로 요청 1건·수락 1건. 종료 후 수락까지 6.069초 | [F04](f04-before-provider.json) |
| Provider 수락 후 DB 갱신 전 SIGKILL | 동일 키 요청 2건·수락 1건 | [F05](f05-after-provider.json) |
| DB에 ACCEPTED 저장 후 ACK 직전 SIGKILL | 재전달 후에도 외부 요청 총 1건·수락 1건 | [F05](f05-before-ack.json) |
| HTTP 응답 유실 | 멱등성 활성 시 동일 키 요청 2건·수락 1건. 비활성 시 요청 1건에서 중단하고 `UNKNOWN`으로 보류 | [F06 활성](f06-response-lost.json) · [F06 비활성](f06-non-idempotent.json) |
| 503 30초 지속 | 총 3번 요청 후 DB `UNKNOWN`으로 보류. 후속 실행에서 RabbitMQ DLQ 0→1건 및 원본 eventId 대사 | [F01 최초 실행](f01-503.json) · [DLQ 직접 대사](f01-503-dlq-recheck.json) |
| 429, HTTP 읽기 타임아웃 | 429는 2.035초 뒤 수락. 타임아웃은 다음 시도에서 수락 1건 | [F02](f02-429.json) · [타임아웃](timeout.json) |
| 재시도 기록 후 ACK 직전 SIGKILL | 재전달 후도 DB 재시도 시각 유지. 예약 시각이 지난 뒤 요청 1건으로 복구 | [F07](f07-retry-persisted.json) |
| HTTP 400 및 DLQ 재처리 | 실패 시 최초 요청 1건, 실제 DLQ에 원래 ID 확인, 운영 SQL로 동일 ID 수락 | [F03·F08](f03-f08-dlq-replay.json) |
| 전용 RabbitMQ 재시작 | 전후 대기 메시지 1건과 동일 payload 확인. Consumer 재개 후 수락 1건 | [F09](f09-broker-restart.json) |

장애 시험은 복구 관측을 위해 발송 Lease 5초와 HTTP 타임아웃 1초를 사용했다. 애플리케이션 기본값은 각각 60초와 10초다. 실행 중 첫 JDI MethodEntry 시도에서 결제 확인 요청이 타임아웃됐다. 특정 함수 위치에 Breakpoint를 설치하는 방식으로 전체 매트릭스를 다시 실행했다. [실행 기록](../../P4_Exec.md)

F01 최초 JSON에는 503 응답 세 건과 DB 종료 상태가 기록됐다. 별도 재실행에서는 요청 간격 1.227초·2.184초, Gateway 수락 0건, DB `UNKNOWN`과 DLQ 적재 1건을 대사했다. AMQP Basic.Get으로 읽은 DLQ 본문의 eventId와 예약 ID가 원본과 일치했다. 후속 결과는 별도 JSON에 두었고 최초 압축본의 SHA-256도 다시 확인했다. [DLQ 재검증 JSON](f01-503-dlq-recheck.json)

## 정상 부하 SLO

8 Journey/s × 40초, 320 Journey 시작. 백분위수는 원시 샘플의 nearest-rank 계산이며, SLO 통과 판정은 각 기준 이내의 샘플 비율을 사용했다.

| 측정 | p95 | p99 | 정상 SLO |
| --- | ---: | ---: | --- |
| 좌석 조회 | 7.781ms | 11.021ms | 100ms / 300ms |
| 좌석 선점 | 6.517ms | 7.994ms | 100ms / 300ms |
| 결제 확인 | 6.656ms | 7.351ms | 200ms / 500ms |
| 확정 이벤트 생성 → 최초 Gateway 수락 | 293ms | 300ms | 10초 / 60초 |

API 계약 정상 응답 1,671/1,671건, 알림 수락 237/237건, 예약 좌석 329석. 정합성 위반·중복 수락·누락·dropped iteration은 각각 0건이었다. 기본 Gradle 테스트 14건과 기존 브로커·SMTP/비동기 E2E 4건이 통과했다. SLO는 격리 환경의 정상 부하 1회 결과다. [SLO 판정](slo-result.json) · [정합성 대사](normal-slo-audit.json)

## 복구 범위

재시도 작업은 MySQL에 저장한다. 발송 결과가 불명확하면 제공자 멱등성 설정을 확인하고, 멱등성이 없으면 `UNKNOWN`을 운영자 확인 대상으로 남긴다. DB 고유 키는 애플리케이션의 작업을 하나로 식별하고, 외부 중복 수락은 제공자가 같은 키를 중복 제거할 때 막을 수 있다. 검증 경계는 테스트 제공자 수락까지다. [처리 정책과 DLQ 절차](../../P4.md#9-dlq-확인-및-재처리)

[증거 압축본](p4-local-evidence.tar.gz) · [SHA-256](p4-local-evidence.sha256)
