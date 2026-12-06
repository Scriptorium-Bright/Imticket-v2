package org.example.ticket.notification.outbox;

import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.time.Instant;
import java.util.List;
import java.util.Optional;

public interface NotificationOutboxRepository extends JpaRepository<NotificationOutbox, String> {
    @Query(value = """
            SELECT * FROM notification_outbox
            WHERE status = 'PENDING' AND next_attempt_at <= :now
            ORDER BY next_attempt_at, event_id LIMIT :limit FOR UPDATE SKIP LOCKED
            """, nativeQuery = true)
    List<NotificationOutbox> lockDue(@Param("now") Instant now, @Param("limit") int limit);

    @Query(value = """
            SELECT * FROM notification_outbox
            WHERE status = 'PROCESSING' AND lease_until <= :now
            ORDER BY lease_until, event_id LIMIT :limit FOR UPDATE SKIP LOCKED
            """, nativeQuery = true)
    List<NotificationOutbox> lockExpired(@Param("now") Instant now, @Param("limit") int limit);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select message from NotificationOutbox message where message.eventId = :eventId")
    Optional<NotificationOutbox> lockEvent(@Param("eventId") String eventId);

    List<NotificationOutbox> findByReservationId(Long reservationId);
}
