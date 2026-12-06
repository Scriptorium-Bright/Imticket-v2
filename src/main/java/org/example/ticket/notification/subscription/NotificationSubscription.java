package org.example.ticket.notification.subscription;

import jakarta.persistence.*;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

import java.time.Instant;

@Entity
@Table(name = "notification_subscription",
        uniqueConstraints = @UniqueConstraint(name = "uk_notification_subscription",
                columnNames = {"member_id", "performance_time_id", "type", "lead_minutes"}),
        indexes = @Index(name = "idx_notification_subscription_fanout",
                columnList = "performance_time_id,type,active,id"))
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class NotificationSubscription {
    public enum Type { SEATS_RELEASED, SALE_OPENING }

    @Id @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    @Column(name = "member_id", nullable = false)
    private Long memberId;
    @Column(name = "performance_time_id", nullable = false)
    private Long performanceTimeId;
    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 24)
    private Type type;
    @Column(name = "lead_minutes", nullable = false)
    private int leadMinutes;
    private boolean active;
    @Column(nullable = false)
    private long generation;
    private Instant activatedAt;

    NotificationSubscription(Long memberId, Long performanceTimeId, Type type, int leadMinutes) {
        this.memberId = memberId;
        this.performanceTimeId = performanceTimeId;
        this.type = type;
        this.leadMinutes = leadMinutes;
    }

    void setActive(boolean active, Instant now) {
        this.active = active;
        generation++;
        if (active) {
            activatedAt = now;
        }
    }
}
