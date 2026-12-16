package org.example.ticket.notification.inbox;

import jakarta.persistence.*;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

import java.time.Instant;

@Entity
@Table(name = "notification_inbox",
        uniqueConstraints = @UniqueConstraint(name = "uk_notification_inbox_member_event",
                columnNames = {"member_id", "event_id"}),
        indexes = {
            @Index(name = "idx_notification_inbox_page", columnList = "member_id,id"),
            @Index(name = "idx_notification_inbox_unread", columnList = "member_id,read_at")
        })
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
// 역할: 회원별 인앱 알림과 읽음 상태 및 참조 대상을 저장한다.
public class NotificationInbox {
    @Id @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    @Column(name = "member_id", nullable = false)
    private Long memberId;
    @Column(name = "event_id", nullable = false, length = 36)
    private String eventId;
    @Column(nullable = false, length = 40)
    private String type;
    @Column(nullable = false, length = 120)
    private String title;
    @Column(nullable = false, length = 500)
    private String body;
    private Long reservationId;
    private Long performanceTimeId;
    private Instant saleOpensAt;
    @Column(nullable = false)
    private Instant createdAt;
    @Column(name = "read_at")
    private Instant readAt;

    // 읽지 않음 상태의 알림 행과 생성 시각을 초기화한다.
    NotificationInbox(Long memberId, String eventId, String type, String title, String body,
                      Long reservationId, Long performanceTimeId, Instant saleOpensAt) {
        this.memberId = memberId;
        this.eventId = eventId;
        this.type = type;
        this.title = title;
        this.body = body;
        this.reservationId = reservationId;
        this.performanceTimeId = performanceTimeId;
        this.saleOpensAt = saleOpensAt;
        this.createdAt = Instant.now();
    }
}
