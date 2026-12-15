package org.example.ticket.notification.outbox;

import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.time.Instant;
import java.util.Collection;
import java.util.List;
import java.util.Optional;

// 역할: 대기·만료 Outbox를 잠금 조회하고 상태 갱신용 행 잠금을 제공한다.
public interface NotificationOutboxRepository extends JpaRepository<NotificationOutbox, String> {
    @Query(value = """
            SELECT * FROM notification_outbox
            WHERE status = 'PENDING' AND next_attempt_at <= :now
            ORDER BY next_attempt_at, event_id LIMIT :limit FOR UPDATE SKIP LOCKED
            """, nativeQuery = true)
    // 재시도 시각이 도래한 PENDING 행을 정렬해 다른 relay가 잠근 행은 건너뛴다.
    List<NotificationOutbox> lockDue(@Param("now") Instant now, @Param("limit") int limit);

    @Query(value = """
            SELECT * FROM notification_outbox
            WHERE status = 'PROCESSING' AND lease_until <= :now
            ORDER BY lease_until, event_id LIMIT :limit FOR UPDATE SKIP LOCKED
            """, nativeQuery = true)
    // 만료된 PROCESSING Lease 행을 먼저 회수할 수 있도록 잠근다.
    List<NotificationOutbox> lockExpired(@Param("now") Instant now, @Param("limit") int limit);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select message from NotificationOutbox message where message.eventId = :eventId")
    // 완료 결과를 쓰기 전에 특정 event 행의 현재 상태를 배타적으로 잠근다.
    Optional<NotificationOutbox> lockEvent(@Param("eventId") String eventId);

    // 예약 기준 Outbox 레코드 대사와 운영 진단에 사용한다.
    List<NotificationOutbox> findByReservationId(Long reservationId);

    // 여러 예약의 Outbox 이벤트 ID를 한 번의 조회로 대사한다.
    List<NotificationOutbox> findAllByReservationIdIn(Collection<Long> reservationIds);
}
