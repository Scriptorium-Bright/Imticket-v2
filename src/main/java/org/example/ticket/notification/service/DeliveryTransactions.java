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
// 역할: 외부 I/O와 분리된 트랜잭션으로 Delivery 상태와 Lease 소유권을 관리한다.
public class DeliveryTransactions {
    private final NotificationDeliveryRepository repository;
    private final ObjectMapper mapper;
    private final MeterRegistry metrics;

    @Value("${notification.email.delivery.lease}")
    private Duration lease;

    @Value("${notification.email.delivery.max-attempts}")
    private int maxAttempts;

    // 외부 호출을 DB transaction 밖에서 수행할 수 있게 영속 상태와 Lease 정보를 전달한다.
    record Claim(Long id, String token, String recipient, Long contactRevision, ReservationConfirmedEvent event,
                 int attempts, boolean deadLetter, boolean idempotentProvider) {}

    @Transactional(isolation = Isolation.READ_COMMITTED)
    // 중복 키 행을 잠그고 새 이벤트 저장 또는 기존 상태의 재전달 처리 후 발송 Lease를 만든다.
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
    // 기한이 도래한 작업을 SKIP LOCKED로 선점하고 만료 PROCESSING을 idempotency 정책에 따라 복구한다.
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
    // Lease 소유권과 event ID를 다시 확인한 뒤 Provider 수락 결과를 커밋한다.
    public boolean markProviderAccepted(ReservationConfirmedEvent event, Claim claim, String providerMessageId) {
        var row = owned(claim);
        if (row == null || !row.getEventId().equals(event.eventId())) {
            return false;
        }
        row.markAccepted(providerMessageId);
        return true;
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    // 외부 결과가 모호한지와 최대 시도 횟수를 적용해 다음 상태를 저장한다.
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
    // DLX publisher 결과가 ACK면 terminal row를 정리하고 실패면 재발행 시각을 예약한다.
    public void finishDeadLetter(Claim claim, boolean accepted) {
        var row = owned(claim);
        if (row != null && accepted) {
            row.finishDeadLetter();
        } else if (row != null) {
            row.defer(row.getStatus(), Instant.now().plusSeconds(5), row.getFailureType(), true);
        }
    }

    // 행을 잠그고 이전 작업자의 stale token 결과를 거부한다.
    private NotificationDelivery owned(Claim claim) {
        return repository.lockById(claim.id())
                .filter(row -> Objects.equals(row.getLeaseToken(), claim.token()))
                .orElse(null);
    }

    // 새 token과 lease를 발급하고 현재 시도 수·DLQ 상태를 consumer 작업 객체에 복사한다.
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

    // 재시도 시 원래 이벤트를 다시 구성할 수 있도록 payload를 JSON으로 저장한다.
    private String serialize(ReservationConfirmedEvent event) {
        try {
            return mapper.writeValueAsString(event);
        } catch (JsonProcessingException failure) {
            throw new IllegalArgumentException("Cannot persist notification event.", failure);
        }
    }

    // DB에 보관한 이벤트 payload를 재시도 가능한 타입으로 복원한다.
    private ReservationConfirmedEvent deserialize(String payload) {
        try {
            return mapper.readValue(payload, ReservationConfirmedEvent.class);
        } catch (JsonProcessingException failure) {
            throw new IllegalStateException("Cannot decode persisted notification event.", failure);
        }
    }
}
