# Run37 피크 재검증 — 2026-12-06

## 판정

실행은 정상 종료했지만, **피크 SLO와 전체 알림 정합성 검사는 실패**했다. 3,000개 여정은 모두 terminal 상태에 도달했고 Dropped iteration은 0건이다. 이는 사용자 여정의 성공 3,000건을 뜻하지 않는다.

## 결과 요약

- 설정: 3,000 VU × 1회, 좌석 1,500석, 대기열 X=200/Y=300, SSH 터널 12개, warm-up 없음. 사전검사 PASS. 사전 캡처에서 P6 app·MySQL은 Docker CPU quota가 없고 RabbitMQ는 1 vCPU quota였다. OCI VM 전체 CPU 사용률은 이 실행에서 수집하지 않았다.
- Queue: 3,000명 입장/종료. 활성 Permit 최대 200, 초당 입장 표본 최대 112, bypass 0건. 입장 대기 p95 104.398초(120초 목표 이내). Join p95 739.785ms(500ms 초과), Status p95 957.227ms·p99 6,010.850ms(200ms·1,000ms 초과).
- 예매: 정확한 응답 9,040/9,926(91.074%, 목표 99.9%). HTTP 503 886건. raw k6 points의 nearest-rank p95/p99는 좌석 조회 4,513/5,791ms(목표 500/1,000), 선점 5,258/7,526ms(500/1,000), 결제 확인 5,488/9,136ms(1,000/2,000)로 모두 미달했다. Dropped iteration 0건. k6 종료 코드는 99이며 60초 안전 가드 종료가 1건 기록됐다.
- 알림: Email 701/702, p95 122.160초; SMS 695/702, p95 108.656초. 목표(확정 알림 p95 10초, p99 60초) 미달. Test Gateway 수락만 측정했으며 실제 메일함/단말 수신은 측정하지 않았다.
- 대사: Outbox/예약 확정 702건, 인앱 702건, 결제 누락 0, 좌석 위반 0. 발행 후 `UNKNOWN`은 Email 1건·SMS 7건. 전체 integrity audit은 false. 주 큐는 Ready/Unacked 0으로 drain됐지만 DLQ는 Email 1→2, SMS 1→7로 증가했다.
- 원인: 503과 지연 증가는 관측했지만 이 실행 자료에는 CPU/GC, Hikari 대기, DB wait의 동시 시계열이 없어 원인은 미확정이다. 702 DB 확정과 641 클라이언트 완료의 차이 61건은 reservation-detail 503 61건과 숫자가 같지만 개별 예약 단위 대사는 하지 않아 인과로 단정하지 않는다.

## 비교 한계

단일 실행이며 X=200/Y=300, 12개 SSH shard 경로다. X=100 최종 검증이나 기존 공개 핫스팟 경로와 독립적인 개선율 비교로 사용할 수 없다. 대량 Email 발행은 이번 실행에 포함되지 않았다.

## 산출물

- `run37-summary.json`: 정규화한 요약 및 해석 경계
- `preflight.json`, `pilot-config.json`: 사전검사와 실제 설정
- `k6-summary.json`, `decision.json`, `p2-audit.json`, `slo-original-checker.json`: 원본 요약/판정
- `broker-samples.jsonl`: Queue 표본
- `k6-points.json.gz`: 446,086,419바이트 raw k6 points 압축본
- `SHA256SUMS`: 파일 무결성 확인용 체크섬

검증 명령: `gzip -t k6-points.json.gz`; `shasum -a 256 -c SHA256SUMS`.
