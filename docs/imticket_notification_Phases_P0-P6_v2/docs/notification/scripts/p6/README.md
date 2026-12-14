# P6 격리 통합 실행

OCI에 있던 `imticket-v2-app:latest`를 JVM 런타임으로 사용했다. 승인된 최종 Boot JAR의 SHA-256을 확정한 뒤 별도 `imticket-p6` Docker 네트워크와 전용 MySQL·RabbitMQ·Redis·Queue 2개·Nginx에 기동했다. 호스트 공개 포트 대신 loopback 및 SSH 터널을 사용했다. P4 비교 JAR와 테스트 번들의 별도 전송은 자동 승인 검토에서 실행되지 않았다. 실제 OCI는 새 스키마 기동을 확인했고, 기존 P4 스키마에서의 이행은 P5에 별도로 검증된 근거가 있다.

- JVM 2 vCPU, Xms 256 MiB / Xmx 768 MiB. MySQL 1.25 vCPU, RabbitMQ 1 vCPU.
- 좌석 락 및 예약좌석 bulk 플래그 사용, 결제 Fake, Email 및 SMS는 앱 내 Fake. 두 채널의 알림 경계는 Fake 수락 후 DB에 `ACCEPTED`가 기록되는 시점이다.
- 피크는 Nginx·Queue 두 인스턴스·Redis, 활성 Permit 200, 초당 입장 25. 정상·병렬은 앱 직접 접속으로 측정했다.
- 로컬 k6를 OCI에 연결했으므로 서버 내부 실행이었던 P2와 부하 생성 위치가 다르다. 기존 수치와 조건별 SLO를 함께 읽는다.

## 부하 실행

필수 서비스 이름과 포트는 `verify-load.py` 상단에 정의한다. 대상 이름을 공유 서비스에 맞춰 바꾸지 않는다. 부하와 SQL seed는 전용 환경에만 실행한다. 계정 생성 JSON과 토큰은 임시 경로에서 사용한다.

```sh
ssh -N -o ExitOnForwardFailure=yes \
  -L 38080:127.0.0.1:38080 -L 38081:127.0.0.1:38081 \
  -L 35672:127.0.0.1:35672 -L 35692:127.0.0.1:35692 \
  -L 35005:127.0.0.1:35005 imticket
```

별도 로컬 셸에서 실행한다.

```sh
p6_phase=docs/imticket_notification_Phases_P0-P6_v2/docs/notification
p6_run=$(mktemp -d /tmp/imticket-p6-run.XXXXXXXX)
python3 "$p6_phase/scripts/p6/verify-load.py" "$p6_run" \
  smoke normal-1 normal-2 normal-3 bulk-300 bulk-1000 fanout peak
```

각 시나리오의 `baseline/decision.json`에 원시 HTTP 포인트로 계산한 SLO와 예약·좌석·결제·Email·SMS·인앱 대사를 함께 남긴다. `broker-samples.jsonl`은 1초 이상 간격으로 수집한 queue ready/unacked 및 피크 Permit 관측이다. 순간 최고를 전수 계측한 지표는 아니다. 압축 보존 대상에서 `*.local.json`, 환경 파일과 계정·JWT·비밀번호가 있는 설정을 제외한다.

피크 실행기는 관리·계측 터널과 별개로 Nginx에 연결하는 SSH 세션 12개를 연다. VU 번호로 loopback 포트 38100~38111을 선택하고 선택한 경로에서 Join부터 Release까지 수행한다. 피크의 Nginx 대상·Permit 한도·3000 VU 조건은 유지한다. 최초 단일 터널 오류와 최종 실행의 측정은 각각 별도 근거로 보존했다. [피크 판정](../../results/p6/decision.md#3000-vu-피크)

### 후속 Email 및 피크 재검증

합성 Email은 `notification.events` Exchange의 `notification.bulk` 키로 발행한다. 배포 후 `rabbitmqctl list_bindings`로 확정과 대량 라우팅을 확인하고, 부하 도중 `rabbitmqctl list_consumers`로 각 Email 큐의 리스너가 1개, 2개인지 확인한다. 정상 및 병렬 비교는 P6 최초 검증과 같은 CPU 제한과 워크로드를 사용한다.

피크 실행기는 데이터 준비 전에 fail-closed preflight를 실행한다. 기준 시나리오 JSON과 실제 전달 JSON, P6 컨테이너 이름·이미지·CPU 제한·purpose label·전용 네트워크, Queue 환경변수·헬스, RabbitMQ 확정/대량 Binding 및 Consumer 수, 유휴 Queue, Nginx 제한 설정, 부하 경로 Health를 읽기 전용으로 확인한다. 앞서 연 관리 터널도 확인한다. `38080`은 계정·fixture API, `35692`는 RabbitMQ 메트릭에 필요하므로 이 SSH 연결을 테스트 내내 유지해야 한다. 메모리 값은 관측해 보고서에 남기지만, 재현 기준 자료에 기대값이 없어 통과 조건으로 쓰지 않는다. 하나라도 다르면 `peak/preflight.json`을 남기고 계정·연락처·좌석 fixture를 만들지 않은 채 중단한다. 결과에는 허용된 설정값과 토폴로지만 저장하며 환경 전체나 인증정보는 수집하지 않는다.

Run37의 설정을 재현할 때는 앱·MySQL의 CPU 제한 해제, Hikari 최대 30개, Queue 인스턴스 2개와 HTTP Worker 각 256개, Permit X=200·Y=300, 120초 Lease, Nginx Join 1,000건/s 및 좌석 조회 300건/s를 적용한다. Run37의 30초 Join 분산과 Status 2초 폴링 조건은 저장된 설정에서 읽는다. 기본 경로는 12개 SSH 터널이며, 직접 공개된 격리 Nginx를 사용하면 전용 direct manifest와 `P6_PEAK_BASE_URL`을 지정한다.

```sh
p6_run=$(mktemp -d /tmp/imticket-p6-run.XXXXXXXX)
P6_PEAK_CONFIG="$p6_phase/scripts/p6/peak-run37.json" \
P6_PREFLIGHT_MANIFEST="$p6_phase/scripts/p6/peak-run37.preflight.json" \
  python3 "$p6_phase/scripts/p6/verify-load.py" "$p6_run" peak
```

직접 경로를 사용할 때는 `P6_PREFLIGHT_MANIFEST="$p6_phase/scripts/p6/peak-run37-direct.preflight.json"`을 지정한다. preflight 자체는 OCI에 부하를 실행하지 않는다.

### Outbox와 Consumer 계측

후속 피크 계측은 활성 Permit 100개, 입장 상한 300건/s 및 확정·대량 Email 리스너 1개·2개로 고정했다. OCI Queue 두 인스턴스에 같은 X/Y를 적용한다. 부하 전, k6 종료, 큐 배출 후의 앱 Prometheus 스냅샷으로 각 구간의 관측 수와 히스토그램 차이를 계산한다.

```sh
p6_run=$(mktemp -d /tmp/imticket-p6-run.XXXXXXXX)
jq '.queue.maxActive = 100 | .admissionTest.maxConcurrentJourneys = 100' \
  "$p6_phase/scripts/p6/peak-run37.json" > "$p6_run/peak-config.json"
P6_PEAK_CONFIG="$p6_run/peak-config.json" \
P6_PREFLIGHT_MANIFEST="$p6_phase/scripts/p6/peak-x100.preflight.json" \
  python3 "$p6_phase/scripts/p6/verify-load.py" --stage-metrics "$p6_run" smoke peak
python3 "$p6_phase/scripts/p6/summarize-stages.py" "$p6_run/peak/baseline"
```

결정론적 오프라인 검증은 `PYTHONDONTWRITEBYTECODE=1 python3 "$p6_phase/scripts/p6/test_preflight.py"`로 실행한다. 이 테스트는 fixture snapshot만 사용하고 OCI·DB·RabbitMQ를 변경하지 않는다.

피크·병렬 측정과 과거 배치 쓰기 대조의 조건, 실패 복구 근거 및 원시 파일은 후속 판정에 정리했다. [Relay 계측 및 판정](../../results/p6/relay/decision.md)

마지막 풀 실험은 공용 30개와 24/6 분리를 비교하고, 24/6에서만 확정 Email Consumer를 1개에서 2개로 바꿨다. 실험 코드를 재현할 때는 증거 압축본의 `experiment/pool-isolation.patch`를 적용하고 격리 컨테이너에 `SPRING_PROFILES_ACTIVE=p6-split-pool`을 지정한다. 같은 압축본에 RabbitMQ 관리 API와 Hikari 표본 스크립트를 보관했다. [최종 수용 범위 및 증거](../../results/p6/closure/decision.md)

## 장애 회귀

부하 종료 후 앱과 MySQL까지 동일한 프로젝트에 속하는지 확인한다. HTTP 타임아웃 및 응답 유실 재검증에서는 로컬 앱·MySQL·독립 HTTP Gateway와 전용 RabbitMQ를 사용한다. 포트는 P3/P4 테스트 하네스를 재사용하며 이때 OCI 앱 터널을 내려 동일 포트의 충돌을 방지한다. RabbitMQ를 OCI에 두는 경우 전용 컨테이너만 35672로 전달한다. 실제 메일함이나 SMS 사업자로는 보내지 않는다.

```sh
python3 "$p6_phase/scripts/p6/verify-faults.py" "$p6_fault_dir" all
```

사용한 MySQL 소켓, 앱 JAR, RabbitMQ 토폴로지 및 각 검증 결과는 [P6 실행 기록](../../P6_Exec.md)에 남긴다.
