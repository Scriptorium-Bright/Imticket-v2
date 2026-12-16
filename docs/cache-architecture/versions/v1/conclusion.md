# V1 Conclusion

V1 reduced median MySQL rows read versus V0 and passed its bounded F01/F01-Q/F02/F07/F08/F09/F10/F13 probes. F10's durable lab provider was reconciled after a pre-response app SIGKILL in 3/3 primary runs; this is not real PG evidence and does not cover a crash after `PAID` reaches the app but before local DB commit. Under the F08 1000ms/200-GET MySQL egress stress, V1 returned 200/200 valid maps in each of three runs and recovered 200/200 after delay removal. This supports V1's read path in that 50-seat GET-only cell; it does not verify booking writes under delay, cache-fill races, durable-storage loss or real PG reconciliation. Queue Redis data loss/failover remains untested. Overall decision: `HOLD / Unverified` pending the hard gates.

Evidence: [architecture](architecture.md) · [performance](performance.md) · [fault tolerance](fault-tolerance.md) · [F01 raw](../../../../experiments/cache-fault-tolerance/raw-results/f01-seat-redis/v1/) · [F01-Q raw](../../../../experiments/cache-fault-tolerance/raw-results/f01q-queue-redis/v1/RC/) · [F02 raw](../../../../experiments/cache-fault-tolerance/raw-results/f02-response-loss/v1/RC/) · [F07 raw](../../../../experiments/cache-fault-tolerance/raw-results/f07-mysql-outage/v1/RC/).

F06 small RC cold/warm probe passed 3/3 (172.2ms/184.4ms p95; 50/0 median rows read). F09 explicit seat-cache keyspace loss and DB rebuild passed 3/3; this retained MySQL and Redis storage and is not a durable-storage-loss test. These findings do not change the overall `HOLD / Unverified` status.

F08 seat Redis, MySQL and Queue Redis endpoint partitions each passed 3/3 within their bounded RC windows. The 100ms egress-delay cell also passed 3/3 with 64/64 reads, 50 DB rows read per cold burst, sampled Hikari pending=0 and acquisition timeout delta=0; its 50-seat scope does not establish behavior under higher load. Queue Redis data loss/failover and SLO behavior remain open.

F13 `allkeys-lru` and `noeviction` passed 3/3 each: map-key eviction rebuilt from DB, rejected writes caused no eviction, and a forced cache miss returned `LOCKED` via DB fallback. No stale map was observed in the fixture. Host OOM and high-load eviction remain untested; the overall decision stays `HOLD / Unverified`.

F11 passed 3/3 in the bounded 20-second-TTL Lua ACL failure cell: the cached map temporarily returned AVAILABLE, a competing booking was rejected by the DB ledger, and the map converged to LOCKED after expiry. This does not measure the normal 2-second TTL or stale-fill/multi-instance races; V1 has no F12 write-back worker.
