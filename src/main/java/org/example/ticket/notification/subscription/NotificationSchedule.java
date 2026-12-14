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
// 역할: 판매 시작 구독의 현재 버전과 다음 도래 시각을 저장한다.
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

    // 구독 ID를 기본키로 사용할 일정 행을 만든다.
    NotificationSchedule(Long subscriptionId) {
        this.subscriptionId = subscriptionId;
    }

    // 구독 활성 여부·버전과 최신 판매 시각으로 이전 예약을 대체하거나 비활성화한다.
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

    // 도래한 schedule을 한 번 발행하도록 due 시각을 지우고 version 포함 event를 만든다.
    InAppEvent enqueue(Instant now) {
        dueAt = null;
        return InAppEvent.sale(eventId, now, memberId, performanceTimeId, subscriptionId,
                saleVersion, subscriptionVersion, leadMinutes, saleOpensAt);
    }
}
