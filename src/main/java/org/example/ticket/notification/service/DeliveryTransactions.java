package org.example.ticket.notification.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import io.micrometer.core.instrument.MeterRegistry;
import lombok.RequiredArgsConstructor;
import org.example.ticket.notification.domain.NotificationDelivery;
import org.example.ticket.notification.domain.NotificationDeliveryStatus;
import org.example.ticket.notification.event.ReservationConfirmedEvent;
import org.example.ticket.notification.repository.NotificationDeliveryRepository;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.time.Duration;
import java.time.Instant;
import java.util.Objects;
import java.util.UUID;

import static org.example.ticket.notification.domain.NotificationDeliveryStatus.*;

@Service
@RequiredArgsConstructor
@ConditionalOnProperty(name = "notification.enabled", havingValue = "true", matchIfMissing = true)
public class DeliveryTransactions {
    private final NotificationDeliveryRepository repository;
    private final ObjectMapper mapper;
    private final MeterRegistry metrics;

    @Value("${notification.email.delivery.lease}")
    private Duration lease;

    @Value("${notification.email.delivery.max-attempts}")
    private int maxAttempts;

    record Claim(Long id, String token, String recipient, Long contactRevision, ReservationConfirmedEvent event,
                 int attempts, boolean deadLetter, boolean idempotentProvider) {}

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Claim receive(ReservationConfirmedEvent event, String channel, String recipient,
                         Long contactRevision, boolean supportsIdempotency) {
        var row = metrics.timer("notification.consumer.delivery.lookup", "channel", channel)
                .record(() -> repository.lockByKey(event.eventId(), channel, recipient).orElse(null));
        if (row == null) {
            var pending = NotificationDelivery.pending(event.eventId(), channel, recipient);
            pending.attachPayload(serialize(event), supportsIdempotency, contactRevision);
            metrics.timer("notification.consumer.delivery.insert", "channel", channel)
                    .record(() -> repository.saveAndFlush(pending));
            return claim(pending, event, Instant.now());
        }
        if (row.getEventPayload() != null || row.getStatus() == ACCEPTED || row.getStatus() == FAILED) {
            return null;
        }
        if (row.getStatus() == PROCESSING) {
            row.attachPayload(serialize(event), false, contactRevision);
            row.noteAmbiguousAttempt();
            row.defer(UNKNOWN, Instant.now(), "LEGACY_PROCESSING", true);
            return null;
        }
        row.attachPayload(serialize(event), supportsIdempotency, contactRevision);
        return claim(row, event, Instant.now());
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Claim claimDue(String channel, boolean supportsIdempotency) {
        Instant now = Instant.now();
        var row = repository.lockNextDue(channel, now).orElse(null);
        if (row == null) {
            return null;
        }
        if (row.getStatus() == PROCESSING) {
            row.noteAmbiguousAttempt();
            if (!supportsIdempotency || !Boolean.TRUE.equals(row.getIdempotentProvider())
                    || row.getAttempts() >= maxAttempts) {
                row.defer(UNKNOWN, now, "LEASE_EXPIRED", true);
            }
        } else if (row.getStatus() == RETRY_WAIT && Boolean.TRUE.equals(row.getAmbiguous())
                && (!supportsIdempotency || !Boolean.TRUE.equals(row.getIdempotentProvider()))) {
            row.defer(UNKNOWN, now, "IDEMPOTENCY_UNAVAILABLE", true);
        }
        return claim(row, deserialize(row.getEventPayload()), now);
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public boolean markProviderAccepted(ReservationConfirmedEvent event, Claim claim, String providerMessageId) {
        var row = owned(claim);
        if (row == null || !row.getEventId().equals(event.eventId())) {
            return false;
        }
        row.markAccepted(providerMessageId);
        return true;
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public NotificationDeliveryStatus markFailure(Claim claim, boolean ambiguous, boolean retry,
                                                  Instant retryAt, String failure) {
        var row = owned(claim);
        if (row == null) {
            return null;
        }
        if (ambiguous) {
            row.noteAmbiguousAttempt();
        }
        var status = RETRY_WAIT;
        if (!retry || claim.attempts() >= maxAttempts) {
            status = Boolean.TRUE.equals(row.getAmbiguous()) ? UNKNOWN : FAILED;
        }
        boolean deadLetter = status != RETRY_WAIT;
        row.defer(status, deadLetter ? Instant.now() : retryAt, failure, deadLetter);
        return status;
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public void finishDeadLetter(Claim claim, boolean accepted) {
        var row = owned(claim);
        if (row != null && accepted) {
            row.finishDeadLetter();
        } else if (row != null) {
            row.defer(row.getStatus(), Instant.now().plusSeconds(5), row.getFailureType(), true);
        }
    }

    private NotificationDelivery owned(Claim claim) {
        return repository.lockById(claim.id())
                .filter(row -> Objects.equals(row.getLeaseToken(), claim.token()))
                .orElse(null);
    }

    private Claim claim(NotificationDelivery row, ReservationConfirmedEvent event, Instant now) {
        String token = UUID.randomUUID().toString();
        boolean deadLetter = Boolean.TRUE.equals(row.getDeadLetterPending());
        if (deadLetter) {
            row.claim(token, now.plus(lease));
        } else {
            row.claimSend(token, now.plus(lease));
        }
        int attempts = row.getAttempts() == null ? 0 : row.getAttempts();
        return new Claim(row.getId(), token, row.getRecipientId(), row.getContactRevision(), event, attempts, deadLetter,
                Boolean.TRUE.equals(row.getIdempotentProvider()));
    }

    private String serialize(ReservationConfirmedEvent event) {
        try {
            return mapper.writeValueAsString(event);
        } catch (JsonProcessingException failure) {
            throw new IllegalArgumentException("Cannot persist notification event.", failure);
        }
    }

    private ReservationConfirmedEvent deserialize(String payload) {
        try {
            return mapper.readValue(payload, ReservationConfirmedEvent.class);
        } catch (JsonProcessingException failure) {
            throw new IllegalStateException("Cannot decode persisted notification event.", failure);
        }
    }
}
