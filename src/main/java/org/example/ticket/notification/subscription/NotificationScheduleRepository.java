package org.example.ticket.notification.subscription;

import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;

import java.time.Instant;
import java.util.List;
import java.util.Optional;

interface NotificationScheduleRepository extends JpaRepository<NotificationSchedule, Long> {
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select s from NotificationSchedule s where s.subscriptionId = :id")
    Optional<NotificationSchedule> lockById(Long id);

    @Query(value = """
            select * from notification_schedule where due_at <= :now
            order by due_at, subscription_id limit :batchSize for update skip locked
            """, nativeQuery = true)
    List<NotificationSchedule> lockDue(Instant now, int batchSize);
}
