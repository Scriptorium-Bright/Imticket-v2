package org.example.ticket.notification.outbox;

import org.example.ticket.notification.event.ReservationConfirmedEvent;
import org.example.ticket.notification.publisher.NotificationPublisher.Outcome;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;

import java.time.Duration;
import java.time.Instant;
import java.util.concurrent.CyclicBarrier;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.stream.Stream;

import static org.assertj.core.api.Assertions.assertThat;

@ActiveProfiles("test")
@SpringBootTest(properties =
        "spring.datasource.url=jdbc:h2:mem:outbox-claims;MODE=MySQL;DB_CLOSE_DELAY=-1;DATABASE_TO_LOWER=TRUE")
class OutboxTransactionsTest {
    private static final Duration LEASE = Duration.ofSeconds(10);

    @Autowired private OutboxTransactions transactions;
    @Autowired private NotificationOutboxRepository repository;

    @BeforeEach
    void clear() {
        repository.deleteAllInBatch();
    }

    @Test
    void onlyTheCurrentLeaseCanFinishAnEvent() {
        var event = createEvent();
        var now = event.occurredAt().plusSeconds(1);
        var first = transactions.claim(now, 1, LEASE).getFirst();
        assertThat(transactions.claim(now.plusSeconds(1), 1, LEASE)).isEmpty();

        var recovered = transactions.claim(now.plus(LEASE).plusSeconds(1), 1, LEASE).getFirst();
        assertThat(recovered.event()).isEqualTo(first.event());
        assertThat(recovered.reclaimed()).isTrue();
        assertThat(recovered.attempts()).isEqualTo(2);
        assertThat(transactions.finish(first, Outcome.ACK, now.plus(LEASE))).isFalse();
        assertThat(transactions.finish(recovered, Outcome.ACK, now.plus(LEASE).plusSeconds(2))).isTrue();
        assertThat(repository.findById(event.eventId()).orElseThrow().getStatus()).isEqualTo(OutboxStatus.PUBLISHED);
    }

    @Test
    void concurrentPollersClaimAnEventOnlyOnce() throws Exception {
        var event = createEvent();
        var now = event.occurredAt().plusSeconds(1);
        var barrier = new CyclicBarrier(2);
        try (var pool = Executors.newFixedThreadPool(2)) {
            var first = pool.submit(() -> {
                barrier.await(5, TimeUnit.SECONDS);
                return transactions.claim(now, 1, LEASE);
            });
            var second = pool.submit(() -> {
                barrier.await(5, TimeUnit.SECONDS);
                return transactions.claim(now, 1, LEASE);
            });
            assertThat(Stream.concat(first.get(5, TimeUnit.SECONDS).stream(),
                    second.get(5, TimeUnit.SECONDS).stream()).toList()).hasSize(1);
        }
    }

    @Test
    void timeoutKeepsTheEventPendingUntilBackoffCompletes() {
        var event = createEvent();
        var now = event.occurredAt().plusSeconds(1);
        var first = transactions.claim(now, 1, LEASE).getFirst();
        assertThat(transactions.finish(first, Outcome.TIMEOUT, now)).isTrue();
        var row = repository.findById(event.eventId()).orElseThrow();
        assertThat(row.getStatus()).isEqualTo(OutboxStatus.PENDING);
        assertThat(row.getLeaseToken()).isNull();
        assertThat(row.getLastFailure()).isEqualTo("TIMEOUT");
        assertThat(transactions.claim(now, 1, LEASE)).isEmpty();
        assertThat(transactions.claim(now.plusSeconds(2), 1, LEASE).getFirst().event().eventId())
                .isEqualTo(event.eventId());
    }

    private ReservationConfirmedEvent createEvent() {
        var event = ReservationConfirmedEvent.create(1L, 2L);
        repository.saveAndFlush(NotificationOutbox.pending(event, 3L));
        return event;
    }
}
