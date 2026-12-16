# 실험 환경

## OCI 전용 스택

성능 재측정은 OCI의 `/home/ubuntu/imticket-seat-cache-lab`에서 실행했다. Compose project는 `imticket-seat-cache`이고 전용 MySQL, Queue Redis, 좌석 Redis, RabbitMQ, Mailpit, Queue API 2개, 앱, Nginx, Prometheus를 사용했다. 기존 팀·운영 데이터와 외부 payment gateway에 연결하지 않고 Fake PG를 썼다.

재측정 시 고정한 조건:

| 설정 | 값 |
|---|---|
| seat fixture / target users | 공연당 1,000석 / 1,500명 |
| 앱 session isolation | RR 및 RC를 별도 그룹으로 실행 |
| queue admission / max active | 25/s / 200 |
| Nginx seat-map / queue-join limit | 25/s / 200/s |
| DB pool max | 30 |
| seat Redis | 128 MiB, `allkeys-lru`, AOF off |
| seat cache TTL | 2 s |
| write-back poll / batch cap | 100 ms / V3 1 job, V4 최대 32 jobs |
| workload | 1 VU당 1 booking journey; 1/2/3-seat 분포 50/35/15; 409이면 재선택 |

현재 실제 container ID, OCI shape, MySQL·Redis patch version, volume mapping, CPU/memory limit, device 이름과 Redis fsync 설정은 장애 실험 직전 OCI preflight 결과에서 기록한다. 성능 Plan의 기대값을 실측 환경값으로 대신하지 않는다.

## Isolated fault scope

fault injection 대상은 위 전용 Compose project 안에 있는 테스트 container와 fixture뿐이다. 시작 전 `docker compose -p imticket-seat-cache ps`, container label/project, network, named volume을 저장하고 다른 프로젝트 container가 명령 대상에 들어가지 않는지 확인한다. Docker volume 전체 삭제 명령은 사용하지 않는다. fixture row 정리는 해당 fixture manifest에 기재된 ID만 대상으로 한다.

seat Redis와 Queue Redis는 역할 및 volume을 분리한다. 좌석 cache 장애는 `seat-redis`만 대상으로 한다. Queue Redis 장애는 별도 cross-cutting test로 구분한다. Redis full loss 시 app cache key만 비우는 경우와 테스트 volume 손실을 분리하고, DB volume은 유지한다.

## 부하 생성과 계측

- 부하는 OCI host의 k6 1.6.1이 생성했고, 앱과 같은 cloud instance에서 실행했다. 이는 앱과 generator 간 CPU·memory 경합을 만들 수 있다.
- k6 raw `report.md`, `k6-summary.json`, `k6-points.json`, `run-metadata.json`, seat inventory, DB snapshot, projection drain 결과를 run directory에 남긴다.
- 외부 sampling은 MySQL global status, Redis `INFO stats/memory/persistence`, Prometheus, OCI host `iostat`를 사용했다. Redis 통계는 Queue/seat Redis를 나눠 수집한다.
- iostat은 OCI host의 공유 device 값이라 서비스별 DB/Redis I/O attribution이 아니다. DB lock wait, MySQL host, OCI host 등 수집기가 없는 metric은 zero가 아닌 unavailable로 표시한다.
- HTTP success, seat conflict, seat-map timeout, payment-verify 5xx, queue wait와 DB 확정 원장은 별도 집계한다.

## 사전 점검 항목

각 fault cell 전에 실제 값을 기록한다. 확인되지 않으면 그 scenario를 시작하지 않는다.

- Compose project label/서비스/container ID/상태와 전용 network·volume
- app image ID/digest, source tree hash, dirty file list, app profile과 cache mode
- MySQL version/session isolation/lock timeout/pool limits 및 schema
- Queue Redis와 seat Redis의 주소·DB index·AOF/RDB·fsync·eviction·maxmemory
- Fake PG의 승인 기록 위치와 독립 조회 명령
- 전체 기존 fixture, projection job count, seat/reservation/payment baseline
- 측정 collector의 실제 수집 상태와 시간 동기화
- system time, timezone, wall-clock offset

## 정리와 보존

각 scenario 후 fixture만 ID 기반으로 제거한다. OCI raw result, SQL verification, logs, container inspect, fault timestamps, recovery report는 그대로 둔다. 테스트 이후에도 필요할 app/DB/Redis service는 다음 실험에 재사용할 수 있다. 프로젝트 stop/remove는 data volume lifecycle과 분리해 기록한다.

## 2026-12-15 fault-phase preflight snapshot

읽기 전용으로 확인했다. 당시 `docker ps`에 실행 중인 container 10개가 있었고 모두 Compose label `imticket-seat-cache`였다. 다른 프로젝트 container는 실행 중이지 않았다. OCI host는 Linux `aarch64`, 4 vCPU, MemTotal 24,555,976 kB, swap 0이다. 이 값은 이후 OCI 변경 여부를 다시 확인해야 하는 시점 snapshot이다.

| Component | Snapshot |
|---|---|
| App | `imticket-seat-cache-app:rerun-1000-1500`, image digest `sha256:cbb1ca7b4d7ce9c0b0eea87a085fee4945c8f2d48eaa5ed14634d9dc8c4fd0cf`; mode `COALESCING`, TTL 2s, poll 100ms, configured DB session RC. Batch size env is unset; code default is 32. |
| MySQL | `mysql:8.4`, server 8.4.13. Global isolation `REPEATABLE-READ`, global lock wait timeout 50s; Buffer Pool 128 MiB, Redo 100 MiB, log buffer 64 MiB, `innodb_flush_log_at_trx_commit=1`, `sync_binlog=1`, binary log enabled, `O_DIRECT`. |
| App DB sessions | 6 `imticket` sessions; all `READ-COMMITTED`, session `innodb_lock_wait_timeout=3s`. |
| Queue Redis | Redis 7.4; named volume `imticket-seat-cache_queue-redis-data`, AOF `yes`, `appendfsync everysec`, RDB snapshots configured, unlimited memory, `noeviction`. |
| Seat Redis | Redis 7.4; anonymous `/data` Docker volume, AOF `no`, no RDB save schedule, maxmemory 128 MiB, `allkeys-lru`. A process/container replacement under this profile is expected to have no recoverable cache persistence; the DB remains present. |
| Database projection queue | `seat_projection_job` had 0 rows at snapshot. |
| Project/ports | `imticket-seat-cache_default`; Nginx `127.0.0.1:28080`, Prometheus `127.0.0.1:29090`. |

No container, volume, data row or Redis key was changed by this preflight. `docker compose ps` showed the dedicated stack only; its named MySQL and Queue Redis volumes were retained. During V4 fault runs the raw stack trace must be saved before recreating the app container.

## 2026-12-16 after F08 capture

At the user's request, all 10 containers carrying the `imticket-seat-cache` Compose project label were stopped and removed after the F08 probes completed. The project-specific app, queue and queue2 images were removed. Shared base images were left untouched. The named MySQL, Queue Redis, RabbitMQ and Prometheus volumes were retained; local raw/processed evidence was preserved. Subsequent OCI probes must recreate the dedicated project and rebuild its custom images before running. No other Compose project was targeted.

## 2026-12-16 after F05 capture

The dedicated project was recreated for the V3/V4 F05 duplicate projection-job replay and controlled rollback/retry probes. After all runs and local evidence capture, all 9 containers carrying the `imticket-seat-cache` Compose label were stopped and removed. The three custom images (`app:rerun-1000-1500`, `queue:latest`, and `queue2:latest`) were removed; shared base images were retained. The named MySQL, Queue Redis, RabbitMQ and Prometheus volumes and all local raw/processed evidence were preserved. Verification found no remaining container or image for this Compose project and confirmed all four named volumes still exist. Older stopped containers from the P6, v2 and notification projects were left untouched to preserve their separate experiment state.

## 2026-12-16 F13 matrix environment

The dedicated stack was recreated after the F05 teardown to run F13. The runner rebuilt the three project images (`app:rerun-1000-1500`, `queue:latest`, `queue2:latest`) and started 10 containers carrying the `imticket-seat-cache` label. F13 ran V1–V4 RC under `allkeys-lru` and `noeviction`, three qualified trials per cell. Each successful probe flushed only the seat Redis keyspace and restored `maxmemory=128 MiB`, `allkeys-lru`; raw result JSON verifies this restoration. The four named MySQL, Queue Redis, RabbitMQ and Prometheus volumes remain. The stack is still running for the next planned fault cells; no other Compose project was targeted.

## 2026-12-16 F08 MySQL network partition

The existing dedicated OCI stack ran F08 MySQL endpoint partition under V0–V4, RC, three repeats each. Protocol v4 fixed the network detach to 40 seconds; all 15 runs restored the original MySQL network aliases and passed the booking/map/job integrity gates. MySQL remained healthy, the application DB-read probe recovered without app restart in all 15 runs, and the four named MySQL/Queue Redis/RabbitMQ/Prometheus volumes were retained. Read-only post-run inspection found 10 running containers with the `imticket-seat-cache` label, all three project-specific app/queue images present, and the MySQL endpoint attached to `imticket-seat-cache_default`.

## 2026-12-16 F08 Queue Redis network partition

Using the same dedicated stack, Queue Redis was detached from `imticket-seat-cache_default` for a 40-second target window while its process, queue services, app, MySQL, Nginx and seat Redis stayed up. V0–V4 RC each ran three primary repeats; all 15 reattached the original aliases, passed the fail-closed and booking/map/job gates, and cleaned their disposable fixtures. The raw directory contains a separate one-run pilot. A local credential-marker scan found a `password=` style field in application container logs, so those app logs remain on the isolated OCI host and were excluded from the local evidence archive; JSON results, preflight, runner output, and Queue service evidence were copied without token or fixture files. The full 10-container project stack remains active for planned DB latency and Hikari pool tests; no unrelated project container or named volume was changed.

## 2026-12-16 F08 MySQL egress-delay stress and OCI cleanup

The F08 probe changed only the host-veth attached to the dedicated MySQL network, starting from `qdisc noqueue`. Its initial cell used 100ms one-way egress delay and 64 simultaneous cold GETs; V0–V4 RC each completed three runs. The follow-up cell used 1000ms one-way egress delay and 200 simultaneous cold GETs; the V0 pilot reproduced Hikari acquisition timeouts, so V0–V4 RC each completed three primary runs. Every primary run restored `noqueue`, reconciled 50 available seats and zero projection backlog, and deleted its fixture. After delay removal, all 15 recovery bursts returned 200/200 valid maps. The corrected V0 pilot is separate from the matrix. An earlier pilot ended before delay injection because the first parser did not normalize `tc` output `1s`; the dedicated qdisc was manually removed and verified.

Only result JSON, preflight, runner exit and qdisc-final-state evidence were copied locally. Application logs, fixture env and transient account files were not copied. A content scan of local transferred evidence found no account token or credential-like application log. Result JSONs retain test fixture IDs/timestamps, not access tokens.

After the last F08 run, `docker compose down --remove-orphans` removed all containers and the dedicated network. OCI `docker ps` showed no running containers; the project label had no remaining containers. Three project-specific images (`app:rerun-1000-1500`, `queue:latest`, `queue2:latest`) and four named volumes (`mysql-data`, `queue-redis-data`, `rabbitmq-data`, `prometheus-data`) remain for the planned follow-up cells. The volumes were not removed. Every F08 raw `tc-final-state.txt` reports `qdisc noqueue`; no unrelated Compose project was targeted.

## 2026-12-16 F10 provider reconciliation matrix

The F10 runner started and tore down the dedicated Compose stack separately for V0–V4 RC, three primary repetitions per version, plus one separate V0 pilot. App was the only container SIGKILLed during each fault; the fake PortOne-shaped provider stayed up during the cell and stored its approval and audit files on the dedicated named volume `imticket-seat-cache_fake-portone-data`. The outbox relay was disabled for this cell while the transactional writer remained enabled. Sanitized result JSON, preflight and runner exit codes were copied locally; provider volume, account files and access tokens were not copied.

Each version runner executed `docker compose down --remove-orphans` on exit. After F10 the project label had no containers and `docker ps` had no running containers. The `app:rerun-1000-1500`, `queue:latest` and `queue2:latest` images remain for follow-up fault cells. All five named project volumes (MySQL, Queue Redis, RabbitMQ, Prometheus and fake provider) remain; no volume was removed. No other project container, image or volume was targeted.

## 2026-12-16 F11 preparation and OCI cleanup

OCI inventory showed no running containers. With the user's authorization, 26 stopped/created containers under the old `imticket-v2` Compose label and 2 stopped `imticket-notify-p0` containers were removed. Three unused legacy images (`imticket-v2-app`, `imticket-v2-queue`, `imticket-v2-queue2`) were removed. The current seat-cache app/queue images, shared base images, and all named volumes were retained. No volume was deleted.

F11 V1 RC received two one-run pilots. Both observed a stale `AVAILABLE` seat map after the MySQL hold commit and a cache callback failure; a second member received HTTP 409 `SEAT_UNAVAILABLE`, the sole active reservation/link remained, and the map converged to `LOCKED` after the 20-second TTL. The first pilot restored EVAL/EVALSHA effective permissions but appended redundant grants to the ACL rule; the runner was tightened to restore the exact stock ACL, and the second pilot confirmed exact ACL equality. These pilots are not part of the primary three-run matrix. Each runner tore down its Compose project; after the second pilot no containers were running. Raw pilot result, preflight and exit-code files were copied locally; fixture/account files were excluded.

## 2026-12-16 F12 transition replay and OCI cleanup

F12 ran on the dedicated OCI Compose environment for V3 and V4 under RC, three primary repetitions per version. The worker was paused during fixture construction, then restarted with batch size 1 and 500ms polling to observe each commit. The runner removed its Compose stack after every experiment group. Sanitized `result.json`, `preflight.txt`, and runner exit codes were copied locally; account/token files were excluded, and the local F12 raw tree passed the secret-marker scan.

After capture, OCI inventory showed no running seat-cache containers. The user's authorization covered removing containers/images that were no longer needed: eight stopped containers from the old `imticket-p6-*` project were removed; all remaining seat-cache experiment containers had already been removed by Compose teardown. The rebuildable custom images `imticket-seat-cache-app:rerun-1000-1500`, `imticket-seat-cache-queue:latest`, and `imticket-seat-cache-queue2:latest` were removed. Shared base images were retained. All five named project volumes (MySQL, Queue Redis, RabbitMQ, Prometheus, fake provider) were retained; no database or Redis volume was deleted. A temporary evidence-transfer tarball was removed after capture. No unrelated running project container was targeted.
