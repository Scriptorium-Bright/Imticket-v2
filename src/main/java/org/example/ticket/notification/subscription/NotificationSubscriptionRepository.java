package org.example.ticket.notification.subscription;

import org.example.ticket.notification.constant.NotificationSubscriptionType;

import jakarta.persistence.LockModeType;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;

import java.time.Instant;
import java.util.List;
import java.util.Optional;

// 역할: 구독 변경과 fanout 대상 페이지를 락과 순서 기준으로 조회한다.
public interface NotificationSubscriptionRepository extends JpaRepository<NotificationSubscription, Long> {
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("""
            select s from NotificationSubscription s where s.memberId = :memberId
            and s.performanceTimeId = :timeId and s.type = :type and s.leadMinutes = :leadMinutes
            """)
    // 회원·회차·타입·leadMinutes의 기존 구독을 잠가 변경 경쟁을 막는다.
    Optional<NotificationSubscription> lockKey(Long memberId, Long timeId, NotificationSubscriptionType type,
                                               int leadMinutes);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select s from NotificationSubscription s where s.id = :id")
    // schedule 소비 시 현재 구독 상태를 배타적으로 확인한다.
    Optional<NotificationSubscription> lockById(Long id);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("""
            select s from NotificationSubscription s where s.performanceTimeId = :timeId and s.type = :type
            and s.active = true and s.id > :afterId and s.activatedAt <= :subscribedBy order by s.id
            """)
    // 이벤트 시점 전에 활성화된 구독만 순서 있는 페이지로 잠근다.
    List<NotificationSubscription> lockActivePage(Long timeId, NotificationSubscriptionType type, long afterId,
                                                  Instant subscribedBy, Pageable page);
}
