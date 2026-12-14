# Bottleneck analysis

Use the evidence chain below for each proposed bottleneck:

1. **Observed:** cite the time-aligned metric or trace that changed (for example, connection acquisition p95 and pending count during a specific load window).
2. **Hypothesis:** name the mechanism that could explain it (for example, worker concurrency increases DB connection hold time and pushes booking requests into acquisition wait).
3. **Verified:** show a controlled intervention or direct trace that changes the suspected mechanism while controls stay stable, and show that the user-facing outcome moves consistently across repetitions.

Correlate request arrival/completion with queue depth/age, producer/consumer rate, connection acquisition and hold time, transaction duration and lock wait, thread-pool queues, JVM CPU/GC, host CPU/memory/disk/network, external call latency, and load-generator capacity. A `pending`, CPU, queue, or slow query observation alone is a saturation symptom, not proof of root cause.

For an asynchronous pipeline, timestamp event creation, outbox claim, publish request, broker confirm/return, consumer delivery, external request/response, DB state commit, and ACK separately. Check clock source and boundary consistency. Outbox state timestamps do not establish broker receipt time unless the protocol records that receipt.

Choose the next experiment to discriminate between hypotheses: vary one primary factor, hold workload/environment/data constant, instrument the missing segment, repeat, and define success from an existing user requirement. If the cause remains ambiguous, keep it a hypothesis and ask for targeted instrumentation rather than proposing a broad rewrite.
