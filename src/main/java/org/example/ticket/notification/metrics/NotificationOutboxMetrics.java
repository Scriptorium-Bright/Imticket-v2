package org.example.ticket.notification.metrics;

import io.micrometer.core.instrument.MeterRegistry;
import org.example.ticket.notification.constant.NotificationPublishOutcome;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.util.Locale;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;

/** Owns the outbox relay's polling, batch, confirm and result metrics. */
@Component
public class NotificationOutboxMetrics {
    private final MeterRegistry registry;
    private long previousPollStarted;

    public NotificationOutboxMetrics(MeterRegistry registry) {
        this.registry = registry;
    }

    public void recordPoll(Runnable operation) {
        long started = System.nanoTime();
        if (previousPollStarted != 0) {
            registry.timer("notification.outbox.poll.interval")
                    .record(started - previousPollStarted, TimeUnit.NANOSECONDS);
        }
        previousPollStarted = started;
        registry.timer("notification.outbox.poll.duration").record(operation);
    }

    public void recordClaim(long durationNanos, boolean empty, int batchSize) {
        registry.timer("notification.outbox.claim", "batch", empty ? "empty" : "nonempty")
                .record(durationNanos, TimeUnit.NANOSECONDS);
        registry.summary("notification.outbox.batch.size").record(batchSize);
    }

    public void claimAge(Duration age) {
        registry.timer("notification.outbox.claim.age").record(age);
    }

    public void reclaimedLease() {
        registry.counter("notification.outbox.lease.reclaimed").increment();
    }

    public <T> T await(Supplier<T> operation) {
        return registry.timer("notification.outbox.await").record(operation);
    }

    public <T> T finish(Supplier<T> operation) {
        return registry.timer("notification.outbox.finish").record(operation);
    }

    public void relayOutcome(boolean updated, NotificationPublishOutcome outcome) {
        registry.counter("notification.outbox.relay", "outcome",
                updated ? label(outcome) : "stale").increment();
    }

    public void stateError() {
        registry.counter("notification.outbox.relay", "outcome", "state_error").increment();
    }

    private String label(NotificationPublishOutcome outcome) {
        return outcome.name().toLowerCase(Locale.ROOT);
    }
}
