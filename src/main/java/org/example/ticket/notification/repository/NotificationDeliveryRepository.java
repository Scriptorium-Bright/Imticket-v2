package org.example.ticket.notification.repository;

import jakarta.persistence.LockModeType;
import org.example.ticket.notification.domain.NotificationDelivery;
import org.example.ticket.notification.constant.NotificationDeliveryStatus;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;

import java.time.Instant;
import java.util.Optional;
import java.util.Collection;
import java.util.List;

// 역할: Delivery의 중복 키, Lease 행 잠금, 다음 재시도 대상을 조회한다.
public interface NotificationDeliveryRepository extends JpaRepository<NotificationDelivery, Long> {
    // event, channel, recipient unique key 기준으로 현재 상태를 조회한다.
    Optional<NotificationDelivery> findByEventIdAndChannelAndRecipientId(
            String eventId,
            String channel,
            String recipientId
    );

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("""
            select d from NotificationDelivery d
            where d.eventId = :eventId and d.channel = :channel and d.recipientId = :recipient
            """)
    // 수신 처리 전 unique key 행이 존재하는 경우 배타적으로 잠근다.
    Optional<NotificationDelivery> lockByKey(String eventId, String channel, String recipient);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select d from NotificationDelivery d where d.id = :id")
    // Lease 결과를 갱신하기 전 Delivery 행을 배타적으로 잠근다.
    Optional<NotificationDelivery> lockById(Long id);

    @Query(value = """
            select * from notification_delivery
            where channel = :channel and next_action_at <= :now and event_payload is not null
            order by next_action_at, id limit 1 for update skip locked
            """, nativeQuery = true)
    // 다음 동작 시각이 지난 retry 또는 만료 Lease 중 하나를 다른 worker와 겹치지 않게 선점한다.
    Optional<NotificationDelivery> lockNextDue(String channel, Instant now);

    // 여러 event ID의 특정 채널·수신자 작업을 대사한다.
    List<NotificationDelivery> findAllByEventIdInAndChannelAndRecipientId(
            Collection<String> eventIds,
            String channel,
            String recipientId
    );

    // 격리된 실행 ID prefix에 해당하는 Delivery 표본을 조회한다.
    List<NotificationDelivery> findAllByEventIdStartingWithAndChannelAndRecipientId(
            String eventIdPrefix,
            String channel,
            String recipientId
    );

    // 실험 ID prefix와 최종 상태별 건수를 DB에서 대사한다.
    long countByEventIdStartingWithAndChannelAndRecipientIdAndStatus(
            String eventIdPrefix,
            String channel,
            String recipientId,
            NotificationDeliveryStatus status
    );
}
