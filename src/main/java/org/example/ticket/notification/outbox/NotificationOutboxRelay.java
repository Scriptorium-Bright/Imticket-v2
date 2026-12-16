package org.example.ticket.notification.outbox;

import org.example.ticket.notification.metrics.NotificationOutboxMetrics;
import org.example.ticket.notification.outbox.dto.OutboxClaim;
import org.example.ticket.notification.outbox.dto.OutboxPublication;
import org.example.ticket.notification.publisher.NotificationPublisher;
import org.example.ticket.notification.constant.NotificationPublishOutcome;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnExpression;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.time.Instant;

@Component
@ConditionalOnExpression("${notification.enabled:true} and ${notification.outbox.relay-enabled:true}")
// 역할: 주기적으로 Outbox를 claim하고 RabbitMQ confirm 결과를 DB 상태에 반영한다.
public class NotificationOutboxRelay {
    private static final Logger log = LoggerFactory.getLogger(NotificationOutboxRelay.class);
    private final OutboxTransactions transactions;
    private final NotificationPublisher publisher;
    private final NotificationOutboxMetrics metrics;
    private final int batchSize;
    private final Duration lease;
    private final Duration confirmTimeout;

    // 잘못된 batch, timeout, 짧은 Lease 설정을 차단하고 relay 의존성을 초기화한다.
    public NotificationOutboxRelay(
            OutboxTransactions transactions,
            NotificationPublisher publisher,
            NotificationOutboxMetrics metrics,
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
    // 고정 지연 주기마다 polling 간격과 batch 처리 시간을 관측한다.
    public void poll() {
        metrics.recordPoll(this::relayBatch);
    }

    // 만료 Lease와 due 이벤트를 claim한 뒤 모두 발행하고 각 결과를 토큰 검증 후 기록한다.
    private void relayBatch() {
        long claimStarted = System.nanoTime();
        var claims = transactions.claim(Instant.now(), batchSize, lease);
        metrics.recordClaim(System.nanoTime() - claimStarted, claims.isEmpty(), claims.size());
        Instant claimedAt = Instant.now();
        var inflight = claims.stream().map(claim -> {
            metrics.claimAge(Duration.between(claim.event().occurredAt(), claimedAt));
            if (claim.reclaimed()) {
                metrics.reclaimedLease();
            }
            return new OutboxPublication(claim, publisher.publish(claim.event(), confirmTimeout));
        }).toList();

        for (OutboxPublication publication : inflight) {
            OutboxClaim claim = publication.claim();
            try {
                NotificationPublishOutcome outcome = metrics.await(publication.result()::join);
                boolean updated = metrics.finish(() -> transactions.finish(claim, outcome, Instant.now()));
                metrics.relayOutcome(updated, outcome);
                if (updated && outcome != NotificationPublishOutcome.ACK) {
                    log.warn("Notification outbox retry: eventId={}, attempt={}, outcome={}",
                            claim.event().eventId(), claim.attempts(), outcome);
                }
            } catch (RuntimeException error) {
                metrics.stateError();
                log.error("Notification outbox result not recorded; lease will expire: eventId={}",
                        claim.event().eventId(), error);
            }
        }
    }
}
