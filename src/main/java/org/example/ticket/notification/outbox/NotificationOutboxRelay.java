package org.example.ticket.notification.outbox;

import io.micrometer.core.instrument.MeterRegistry;
import org.example.ticket.notification.outbox.OutboxTransactions.Claim;
import org.example.ticket.notification.publisher.NotificationPublisher;
import org.example.ticket.notification.publisher.NotificationPublisher.Outcome;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnExpression;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.time.Instant;
import java.util.Locale;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;

@Component
@ConditionalOnExpression("${notification.enabled:true} and ${notification.outbox.relay-enabled:true}")
public class NotificationOutboxRelay {
    private static final Logger log = LoggerFactory.getLogger(NotificationOutboxRelay.class);
    private final OutboxTransactions transactions;
    private final NotificationPublisher publisher;
    private final MeterRegistry metrics;
    private final int batchSize;
    private final Duration lease;
    private final Duration confirmTimeout;
    private long previousPollStarted;

    public NotificationOutboxRelay(
            OutboxTransactions transactions,
            NotificationPublisher publisher,
            MeterRegistry metrics,
            @Value("${notification.outbox.batch-size:16}") int batchSize,
            @Value("${notification.outbox.lease:60s}") Duration lease,
            @Value("${notification.outbox.confirm-timeout:2s}") Duration confirmTimeout
    ) {
        if (batchSize < 1 || confirmTimeout.toMillis() < 1 || lease.compareTo(confirmTimeout) <= 0) {
            throw new IllegalArgumentException("Outbox requires a positive batch and a lease longer than confirm timeout");
        }
        this.transactions = transactions;
        this.publisher = publisher;
        this.metrics = metrics;
        this.batchSize = batchSize;
        this.lease = lease;
        this.confirmTimeout = confirmTimeout;
    }

    @Scheduled(fixedDelayString = "${notification.outbox.poll-delay:250ms}", scheduler = "notificationOutboxScheduler")
    public void poll() {
        long started = System.nanoTime();
        if (previousPollStarted != 0) {
            metrics.timer("notification.outbox.poll.interval")
                    .record(started - previousPollStarted, TimeUnit.NANOSECONDS);
        }
        previousPollStarted = started;
        metrics.timer("notification.outbox.poll.duration").record(this::relayBatch);
    }

    private void relayBatch() {
        long claimStarted = System.nanoTime();
        var claims = transactions.claim(Instant.now(), batchSize, lease);
        metrics.timer("notification.outbox.claim", "batch", claims.isEmpty() ? "empty" : "nonempty")
                .record(System.nanoTime() - claimStarted, TimeUnit.NANOSECONDS);
        metrics.summary("notification.outbox.batch.size").record(claims.size());
        Instant claimedAt = Instant.now();
        var inflight = claims.stream().map(claim -> {
            metrics.timer("notification.outbox.claim.age")
                    .record(Duration.between(claim.event().occurredAt(), claimedAt));
            if (claim.reclaimed()) {
                metrics.counter("notification.outbox.lease.reclaimed").increment();
            }
            return new Publication(claim, publisher.publish(claim.event(), confirmTimeout));
        }).toList();

        for (Publication publication : inflight) {
            Claim claim = publication.claim();
            try {
                Outcome outcome = metrics.timer("notification.outbox.await").record(publication.result()::join);
                boolean updated = metrics.timer("notification.outbox.finish")
                        .record(() -> transactions.finish(claim, outcome, Instant.now()));
                metrics.counter("notification.outbox.relay", "outcome",
                        updated ? outcome.name().toLowerCase(Locale.ROOT) : "stale").increment();
                if (updated && outcome != Outcome.ACK) {
                    log.warn("Notification outbox retry: eventId={}, attempt={}, outcome={}",
                            claim.event().eventId(), claim.attempts(), outcome);
                }
            } catch (RuntimeException error) {
                metrics.counter("notification.outbox.relay", "outcome", "state_error").increment();
                log.error("Notification outbox result not recorded; lease will expire: eventId={}",
                        claim.event().eventId(), error);
            }
        }
    }

    private record Publication(Claim claim, CompletableFuture<Outcome> result) {
    }
}
