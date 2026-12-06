package org.example.ticket.notification.repository;

import jakarta.persistence.LockModeType;
import org.example.ticket.notification.domain.NotificationDelivery;
import org.example.ticket.notification.domain.NotificationDeliveryStatus;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;

import java.time.Instant;
import java.util.Optional;
import java.util.Collection;
import java.util.List;

public interface NotificationDeliveryRepository extends JpaRepository<NotificationDelivery, Long> {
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
    Optional<NotificationDelivery> lockByKey(String eventId, String channel, String recipient);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select d from NotificationDelivery d where d.id = :id")
    Optional<NotificationDelivery> lockById(Long id);

    @Query(value = """
            select * from notification_delivery
            where channel = :channel and next_action_at <= :now and event_payload is not null
            order by next_action_at, id limit 1 for update skip locked
            """, nativeQuery = true)
    Optional<NotificationDelivery> lockNextDue(String channel, Instant now);

    List<NotificationDelivery> findAllByEventIdInAndChannelAndRecipientId(
            Collection<String> eventIds,
            String channel,
            String recipientId
    );

    List<NotificationDelivery> findAllByEventIdStartingWithAndChannelAndRecipientId(
            String eventIdPrefix,
            String channel,
            String recipientId
    );

    long countByEventIdStartingWithAndChannelAndRecipientIdAndStatus(
            String eventIdPrefix,
            String channel,
            String recipientId,
            NotificationDeliveryStatus status
    );
}
