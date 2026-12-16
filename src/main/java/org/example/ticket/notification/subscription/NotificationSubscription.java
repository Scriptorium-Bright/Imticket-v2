package org.example.ticket.notification.subscription;

import jakarta.persistence.*;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.example.ticket.notification.constant.NotificationSubscriptionType;

import java.time.Instant;

@Entity
@Table(name = "notification_subscription",
        uniqueConstraints = @UniqueConstraint(name = "uk_notification_subscription",
                columnNames = {"member_id", "performance_time_id", "type", "lead_minutes"}),
        indexes = @Index(name = "idx_notification_subscription_fanout",
                columnList = "performance_time_id,type,active,id"))
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
// 역할: 회원·회차·알림 종류별 구독과 활성 세대를 보관한다.
public class NotificationSubscription {
    @Id @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    @Column(name = "member_id", nullable = false)
    private Long memberId;
    @Column(name = "performance_time_id", nullable = false)
    private Long performanceTimeId;
    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 24)
    private NotificationSubscriptionType type;
    @Column(name = "lead_minutes", nullable = false)
    private int leadMinutes;
    private boolean active;
    @Column(nullable = false)
    private long generation;
    private Instant activatedAt;

    // 유니크 구독 키에 해당하는 비활성 row를 새로 만든다.
    NotificationSubscription(Long memberId, Long performanceTimeId, NotificationSubscriptionType type, int leadMinutes) {
        this.memberId = memberId;
        this.performanceTimeId = performanceTimeId;
        this.type = type;
        this.leadMinutes = leadMinutes;
    }

    // 활성 상태를 바꾸고 재구독 때마다 generation을 올려 이전 이벤트를 무효화한다.
    void setActive(boolean active, Instant now) {
        this.active = active;
        generation++;
        if (active) {
            activatedAt = now;
        }
    }
}
