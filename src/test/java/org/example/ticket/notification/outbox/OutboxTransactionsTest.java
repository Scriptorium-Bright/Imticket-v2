package org.example.ticket.notification.outbox;

import org.example.ticket.notification.constant.OutboxStatus;

import org.example.ticket.notification.event.ReservationConfirmedEvent;
import org.example.ticket.notification.constant.NotificationPublishOutcome;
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
// 역할: Lease Token, 동시 poller, timeout backoff의 DB 상태 전이를 검증한다.
class OutboxTransactionsTest {
    private static final Duration LEASE = Duration.ofSeconds(10);

    @Autowired private OutboxTransactions transactions;
    @Autowired private NotificationOutboxRepository repository;

    @BeforeEach
    // 각 테스트가 이전 Outbox row를 읽지 않도록 테이블을 정리한다.
    void clear() {
        repository.deleteAllInBatch();
    }

    @Test
    // 만료 뒤 재claim한 작업자만 현재 token으로 이벤트를 완료할 수 있는지 확인한다.
    void onlyTheCurrentLeaseCanFinishAnEvent() {
        var event = createEvent();
        var now = event.occurredAt().plusSeconds(1);
        var first = transactions.claim(now, 1, LEASE).getFirst();
        assertThat(transactions.claim(now.plusSeconds(1), 1, LEASE)).isEmpty();

        var recovered = transactions.claim(now.plus(LEASE).plusSeconds(1), 1, LEASE).getFirst();
        assertThat(recovered.event()).isEqualTo(first.event());
        assertThat(recovered.reclaimed()).isTrue();
        assertThat(recovered.attempts()).isEqualTo(2);
        assertThat(transactions.finish(first, NotificationPublishOutcome.ACK, now.plus(LEASE))).isFalse();
        assertThat(transactions.finish(recovered, NotificationPublishOutcome.ACK, now.plus(LEASE).plusSeconds(2))).isTrue();
        assertThat(repository.findById(event.eventId()).orElseThrow().getStatus()).isEqualTo(OutboxStatus.PUBLISHED);
    }

    @Test
    // 동시 poller가 SKIP LOCKED로 동일 대기 행을 중복 claim하지 않는지 검증한다.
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
    // confirm timeout 뒤 이벤트가 backoff 시각까지 대기하고 이후 다시 claim되는지 확인한다.
    void timeoutKeepsTheEventPendingUntilBackoffCompletes() {
        var event = createEvent();
        var now = event.occurredAt().plusSeconds(1);
        var first = transactions.claim(now, 1, LEASE).getFirst();
        assertThat(transactions.finish(first, NotificationPublishOutcome.TIMEOUT, now)).isTrue();
        var row = repository.findById(event.eventId()).orElseThrow();
        assertThat(row.getStatus()).isEqualTo(OutboxStatus.PENDING);
        assertThat(row.getLeaseToken()).isNull();
        assertThat(row.getLastFailure()).isEqualTo("TIMEOUT");
        assertThat(transactions.claim(now, 1, LEASE)).isEmpty();
        assertThat(transactions.claim(now.plusSeconds(2), 1, LEASE).getFirst().event().eventId())
                .isEqualTo(event.eventId());
    }

    // transaction 상태 테스트용 고유 확정 이벤트를 만든다.
    private ReservationConfirmedEvent createEvent() {
        var event = ReservationConfirmedEvent.create(1L, 2L);
        repository.saveAndFlush(NotificationOutbox.pending(event, 3L));
        return event;
    }
}
