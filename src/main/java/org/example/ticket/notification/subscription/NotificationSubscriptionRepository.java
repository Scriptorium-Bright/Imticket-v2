package org.example.ticket.notification.subscription;

import jakarta.persistence.LockModeType;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;

import java.time.Instant;
import java.util.List;
import java.util.Optional;

public interface NotificationSubscriptionRepository extends JpaRepository<NotificationSubscription, Long> {
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("""
            select s from NotificationSubscription s where s.memberId = :memberId
            and s.performanceTimeId = :timeId and s.type = :type and s.leadMinutes = :leadMinutes
            """)
    Optional<NotificationSubscription> lockKey(Long memberId, Long timeId, NotificationSubscription.Type type,
                                               int leadMinutes);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select s from NotificationSubscription s where s.id = :id")
    Optional<NotificationSubscription> lockById(Long id);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("""
            select s from NotificationSubscription s where s.performanceTimeId = :timeId and s.type = :type
            and s.active = true and s.id > :afterId and s.activatedAt <= :subscribedBy order by s.id
            """)
    List<NotificationSubscription> lockActivePage(Long timeId, NotificationSubscription.Type type, long afterId,
                                                  Instant subscribedBy, Pageable page);
}
