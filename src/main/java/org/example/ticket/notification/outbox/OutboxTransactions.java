package org.example.ticket.notification.outbox;

import org.example.ticket.notification.constant.OutboxStatus;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import org.example.ticket.notification.event.InAppEvent;
import org.example.ticket.notification.event.NotificationEvent;
import org.example.ticket.notification.constant.NotificationPublishOutcome;
import org.example.ticket.notification.outbox.dto.OutboxClaim;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

@Service
@RequiredArgsConstructor
// 역할: Outbox Claim과 결과 기록을 짧은 DB 트랜잭션 단위로 제공한다.
public class OutboxTransactions {
    private final NotificationOutboxRepository repository;
    private final ObjectMapper mapper;

    @Transactional(isolation = Isolation.READ_COMMITTED)
    // 만료 PROCESSING을 먼저 회수하고 남은 batch 자리에 due PENDING 행을 SKIP LOCKED로 선점한다.
    public List<OutboxClaim> claim(Instant now, int batchSize, Duration lease) {
        var rows = new ArrayList<>(repository.lockExpired(now, batchSize));
        if (rows.size() < batchSize) {
            rows.addAll(repository.lockDue(now, batchSize - rows.size()));
        }
        Instant leaseUntil = now.plus(lease);
        return rows.stream().map(row -> {
            boolean reclaimed = row.getStatus() == OutboxStatus.PROCESSING;
            String token = UUID.randomUUID().toString();
            row.claim(token, leaseUntil);
            return new OutboxClaim(event(row), token, row.getAttempts(), reclaimed);
        }).toList();
    }

    @Transactional
    // 현재 Lease Token 소유권을 확인한 뒤 ACK는 완료, 그 외 결과는 지수 backoff로 예약한다.
    public boolean finish(OutboxClaim claim, NotificationPublishOutcome result, Instant now) {
        var row = repository.lockEvent(claim.event().eventId()).orElse(null);
        if (row == null || !row.owns(claim.token())) {
            return false;
        }
        if (result == NotificationPublishOutcome.ACK) {
            row.published(now);
        } else {
            long seconds = Math.min(30, 1L << Math.min(5, claim.attempts() - 1));
            row.retry(now.plusSeconds(seconds), result.name());
        }
        return true;
    }

    // payload 유무에 따라 정규 확정 이벤트 또는 저장된 인앱 이벤트를 복원한다.
    private NotificationEvent event(NotificationOutbox row) {
        if (row.getEventPayload() == null) {
            return row.event();
        }
        try {
            return mapper.readValue(row.getEventPayload(), InAppEvent.class);
        } catch (JsonProcessingException failure) {
            throw new IllegalStateException("Cannot read outbox event " + row.getEventId(), failure);
        }
    }

}
