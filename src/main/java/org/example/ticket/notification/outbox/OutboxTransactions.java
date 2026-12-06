package org.example.ticket.notification.outbox;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import org.example.ticket.notification.event.InAppEvent;
import org.example.ticket.notification.event.NotificationEvent;
import org.example.ticket.notification.publisher.NotificationPublisher.Outcome;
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
public class OutboxTransactions {
    private final NotificationOutboxRepository repository;
    private final ObjectMapper mapper;

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public List<Claim> claim(Instant now, int batchSize, Duration lease) {
        var rows = new ArrayList<>(repository.lockExpired(now, batchSize));
        if (rows.size() < batchSize) {
            rows.addAll(repository.lockDue(now, batchSize - rows.size()));
        }
        Instant leaseUntil = now.plus(lease);
        return rows.stream().map(row -> {
            boolean reclaimed = row.getStatus() == OutboxStatus.PROCESSING;
            String token = UUID.randomUUID().toString();
            row.claim(token, leaseUntil);
            return new Claim(event(row), token, row.getAttempts(), reclaimed);
        }).toList();
    }

    @Transactional
    public boolean finish(Claim claim, Outcome result, Instant now) {
        var row = repository.lockEvent(claim.event().eventId()).orElse(null);
        if (row == null || !row.owns(claim.token())) {
            return false;
        }
        if (result == Outcome.ACK) {
            row.published(now);
        } else {
            long seconds = Math.min(30, 1L << Math.min(5, claim.attempts() - 1));
            row.retry(now.plusSeconds(seconds), result.name());
        }
        return true;
    }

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

    public record Claim(NotificationEvent event, String token, long attempts, boolean reclaimed) {
    }
}
