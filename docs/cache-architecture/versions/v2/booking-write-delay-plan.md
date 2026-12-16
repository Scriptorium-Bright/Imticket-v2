# V2 booking writes under MySQL response delay · Plan

## Question

The existing F08 100ms and 1000ms MySQL egress-delay cells exercise seat-map GETs only. This probe checks whether V2 reservation creation can commit and reconcile its Redis projection while MySQL responses are delayed.

## Scope

- V2 WRITE_THROUGH only.
- Dedicated OCI Compose project imticket-seat-cache.
- One disposable 1,000-seat fixture per repeat, using the existing musical-low profile.
- One baseline pre-reserve with no injected delay, followed by one pre-reserve with delay applied to the MySQL container egress interface.
- RC is the primary isolation because existing V2 fault cells use RC. RR may be run as a separately labeled follow-up.
- Delay cells: 100ms and 1000ms one-way MySQL egress delay, three repeats each.
- Production-like V2 cache TTL: 2 seconds.
- No payment provider call is made. The probe covers reservation, seat, idempotency writes, and the V2 after-commit cache callback.

## Method

For each repeat:

1. Verify the dedicated app, MySQL, and seat Redis containers and confirm the configured transaction isolation.
2. Create a fresh test account and disposable 1,000-seat performance fixture.
3. Warm the seat map, create one baseline reservation, and verify its DB ledger, physical seat, idempotency key, and map status.
4. Warm the map for a second seat, start one-way MySQL egress delay, and issue one reservation request without automatic retry.
5. Record client duration/status, Hikari metrics, MySQL global counter deltas, V2 cache callback counters, DB state, and qdisc state.
6. Remove the delay in a finally path. If the request outcome was ambiguous, replay only the same idempotency key after delay removal.
7. Verify exactly one idempotency row and seat link, PENDING_PAYMENT plus LOCKED, and a matching public seat map.
8. Delete only the verified disposable fixture. Preserve raw evidence and leave an unverified fixture for investigation.

## Safety and interpretation

- The probe refuses a live performance workload or an already populated dedicated Compose project.
- Network shaping is restricted to the MySQL container veth in the dedicated project; an unexpected preexisting qdisc aborts the run.
- The cleanup removes only the qdisc value installed by this probe and stops/removes the dedicated Compose containers without deleting named volumes.
- A failed or timed-out HTTP request is not retried while latency is active. Same-key replay after recovery is used only to resolve an ambiguous outcome.
- A successful booking, zero duplicate links, and a matching map are correctness observations for this fixture. They do not establish production capacity, payment-provider correctness, or storage durability.
- Global MySQL counters include fixture and server activity and are supporting indicators, not seat-only attribution.

## Completion criteria

- Three isolated repeats per delay cell complete.
- Every delay is removed and the qdisc returns to noqueue.
- DB, idempotency, seat-map, and same-key replay evidence is retained.
- Any request timeout or stale cache observation is reported separately from the integrity result.
