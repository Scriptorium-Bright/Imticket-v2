package org.example.ticket.notification.subscription;

import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;

import java.time.Instant;
import java.util.List;
import java.util.Optional;

// 역할: 판매 알림 일정을 잠그고 due row를 여러 scheduler가 나눠 선점한다.
interface NotificationScheduleRepository extends JpaRepository<NotificationSchedule, Long> {
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select s from NotificationSchedule s where s.subscriptionId = :id")
    // 일정 변경과 polling 간 경합을 막기 위해 구독 ID 행을 잠근다.
    Optional<NotificationSchedule> lockById(Long id);

    @Query(value = """
            select * from notification_schedule where due_at <= :now
            order by due_at, subscription_id limit :batchSize for update skip locked
            """, nativeQuery = true)
    // 도래 작업을 정렬해 batch 크기만큼 SKIP LOCKED로 분할한다.
    List<NotificationSchedule> lockDue(Instant now, int batchSize);
}
