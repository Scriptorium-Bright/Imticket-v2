package org.example.ticket.notification.subscription;

import jakarta.persistence.*;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.example.ticket.notification.event.InAppEvent;
import org.example.ticket.performance.domain.PerformanceTime;

import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.UUID;

@Entity
@Table(name = "notification_schedule",
        indexes = @Index(name = "idx_notification_schedule_due", columnList = "due_at,subscription_id"))
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
class NotificationSchedule {
    @Id
    @Column(name = "subscription_id")
    private Long subscriptionId;
    private Long memberId;
    private Long performanceTimeId;
    private long subscriptionVersion;
    private long saleVersion;
    private int leadMinutes;
    private Instant saleOpensAt;
    @Column(name = "due_at")
    private Instant dueAt;
    @Column(length = 36)
    private String eventId;

    NotificationSchedule(Long subscriptionId) {
        this.subscriptionId = subscriptionId;
    }

    void replace(NotificationSubscription subscription, PerformanceTime time, Instant now) {
        memberId = subscription.getMemberId();
        performanceTimeId = time.getId();
        subscriptionVersion = subscription.getGeneration();
        saleVersion = time.saleVersion();
        leadMinutes = subscription.getLeadMinutes();
        saleOpensAt = time.getSaleOpensAt();
        eventId = UUID.randomUUID().toString();
        dueAt = saleOpensAt == null ? null : saleOpensAt.minus(leadMinutes, ChronoUnit.MINUTES);
        if (!subscription.isActive() || dueAt != null && dueAt.isBefore(now)) {
            dueAt = null;
        }
    }

    InAppEvent enqueue(Instant now) {
        dueAt = null;
        return InAppEvent.sale(eventId, now, memberId, performanceTimeId, subscriptionId,
                saleVersion, subscriptionVersion, leadMinutes, saleOpensAt);
    }
}
