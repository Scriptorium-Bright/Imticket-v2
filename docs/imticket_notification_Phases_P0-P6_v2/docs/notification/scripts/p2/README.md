# P2 격리 환경 실행

## 스택 준비

OCI 서버에서 Docker Compose, Java 21과 Python 3.10 이상을 사용한다. 실험 도구와 컨테이너가 마운트할 파일은 서버 홈의 `imticket-notify-p2.<id>` 디렉터리에 둔다. Snap Docker에서 `/tmp`의 파일을 마운트하면 실패할 수 있다.

1. 저장소에서 `./gradlew bootJar --offline`으로 현재 소스의 실행 JAR를 빌드한다. JAR를 `app.jar`로 복사하고 `sha256sum app.jar`를 기록한다.
2. 이 디렉터리의 `compose.yml`, `prometheus.yml`, `run.py`, `PublishEmails.java`를 격리 디렉터리에 복사한다. 저장소의 `k6/pilot.js`, `k6/lib/`, `k6/scripts/*.py`, `k6/docs/metric-inventory.json`, `k6/config/{profiles,fixture-template,baseline.single-attempt.example}.json`을 같은 상대 위치로 복사한다.
3. `chmod +x run.py`를 실행하고 `output/`, `bin/`, `lib/`를 만든다. k6 1.6.1 Linux 바이너리를 `bin/k6`에 두고, Boot JAR의 `BOOT-INF/lib/amqp-client-*.jar`와 `BOOT-INF/lib/slf4j-api-*.jar`를 `lib/`에 풀어 `javac -cp 'lib/*' PublishEmails.java`를 실행한다.
4. 권한 600의 `.env`에 Java 21 컨테이너 이미지 `P2_APP_RUNTIME`과 임의로 생성한 `P2_DB_PASSWORD`, `P2_DB_ROOT_PASSWORD`, `P2_RABBIT_PASSWORD`, `P2_JWT_SECRET`을 설정한다. `docker compose up -d --wait` 후 `curl -fsS http://127.0.0.1:38080/actuator/health`에서 UP을 확인한다.

## 실행 및 결과

```sh
set -a
source .env
set +a
python3 -u run.py smoke
python3 -u run.py matrix
```

특정 조건을 다시 실행하려면 `run.py matrix A1 B1`처럼 지정한다. 같은 이름의 시도는 별도의 결과 디렉터리에 저장한다. 모의 결제와 0ms Fake HTTP 게이트웨이를 사용하며, 예약 워밍업과 본 실험에는 각각 새 fixture를 쓴다. 발행기는 실제 예약 확인 알림과 별도로 합성 이벤트를 RabbitMQ에 발행한다. 매 실행은 k6와 DB의 결제·좌석 수, 예약 ID별 수락, 합성 event ID별 수락과 DB 상태를 대조한다.

`output/<시도>/attempt.json`에 실제 k6 결과 디렉터리가 연결된다. EPS는 `injector.json`의 단조 시계로 집계한 초별 건수를 기준으로 확인한다. `p2-prometheus/`에는 서비스, JVM, DB 풀, RabbitMQ 지표의 원본을 JSON으로 저장한다. 종료 큐 상태는 RabbitMQ 관리 명령으로 확인하고 큐 회복 시점은 Prometheus 샘플과 함께 해석한다.

원시 결과를 복사한 뒤 저장소에서 `python3 summarize.py <압축 해제 디렉터리>`를 실행해 JSON을 요약한다. 보존 대상은 `output/`, `k6/results/`, 스택 설정과 이미지 식별자다. `.env`와 계정·토큰이 담긴 `k6/fixtures/*.local.json`은 제외한다. 실험 환경 정리는 별도 Compose 프로젝트 디렉터리에서 `docker compose down -v`로 한다.
