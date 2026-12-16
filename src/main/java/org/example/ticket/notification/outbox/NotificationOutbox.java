package org.example.ticket.notification.outbox;

import org.example.ticket.notification.constant.OutboxStatus;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Index;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.example.ticket.notification.event.InAppEvent;
import org.example.ticket.notification.event.ReservationConfirmedEvent;

import java.time.Instant;

@Entity
@Table(name = "notification_outbox",
        uniqueConstraints = @UniqueConstraint(name = "uk_outbox_reservation_event",
                columnNames = {"reservation_id", "event_type"}),
        indexes = {
                @Index(name = "idx_outbox_pending", columnList = "status,next_attempt_at,event_id"),
                @Index(name = "idx_outbox_lease", columnList = "status,lease_until,event_id")
        })
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
// 역할: 도메인 알림 이벤트를 발행 대기·선점·완료·재시도 상태로 영속화한다.
public class NotificationOutbox {
    @Id
    @Column(name = "event_id", length = 36)
    private String eventId;
    @Column(name = "event_type", nullable = false, length = 40)
    private String eventType;
    @Column(nullable = false)
    private int eventVersion;
    @Column(name = "reservation_id")
    private Long reservationId;
    private Long paymentOrderId;
    @Column(nullable = false)
    private Long memberId;
    @Column(nullable = false)
    private Instant occurredAt;
    @Column(length = 8192)
    private String eventPayload;
    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 16)
    private OutboxStatus status;
    @Column(nullable = false)
    private long attempts;
    @Column(name = "next_attempt_at")
    private Instant nextAttemptAt;
    @Column(name = "lease_until")
    private Instant leaseUntil;
    @Column(length = 36)
    private String leaseToken;
    private Instant publishedAt;
    @Column(length = 32)
    private String lastFailure;

    // 확정 이벤트의 정규 필드를 Outbox PENDING 행으로 만든다.
    public static NotificationOutbox pending(ReservationConfirmedEvent event, Long paymentOrderId) {
        var outbox = new NotificationOutbox();
        outbox.eventId = event.eventId();
        outbox.eventType = event.eventType();
        outbox.eventVersion = event.eventVersion();
        outbox.reservationId = event.reservationId();
        outbox.paymentOrderId = paymentOrderId;
        outbox.memberId = event.memberId();
        outbox.occurredAt = event.occurredAt();
        outbox.status = OutboxStatus.PENDING;
        outbox.nextAttemptAt = event.occurredAt();
        return outbox;
    }

    // 다형성 인앱 이벤트의 JSON payload와 인덱싱 필드를 Outbox 행에 함께 저장한다.
    static NotificationOutbox pending(InAppEvent event, Long paymentOrderId, String payload) {
        var row = new NotificationOutbox();
        row.eventId = event.eventId();
        row.eventType = event.eventType();
        row.eventVersion = event.eventVersion();
        row.reservationId = event.reservationId();
        row.paymentOrderId = paymentOrderId;
        row.memberId = event.memberId();
        row.occurredAt = event.occurredAt();
        row.eventPayload = payload;
        row.status = OutboxStatus.PENDING;
        row.nextAttemptAt = event.occurredAt();
        return row;
    }

    // 정규 컬럼에 저장된 확정 이벤트를 relay가 발행할 이벤트 객체로 복원한다.
    ReservationConfirmedEvent event() {
        return new ReservationConfirmedEvent(eventId, eventType, eventVersion, reservationId, memberId, occurredAt);
    }

    // 행을 PROCESSING으로 바꾸고 Lease 소유권과 만료 시각을 기록한다.
    void claim(String token, Instant until) {
        status = OutboxStatus.PROCESSING;
        leaseToken = token;
        leaseUntil = until;
        nextAttemptAt = null;
        attempts++;
    }

    // 현재 행이 전달된 Lease Token의 소유자인지 확인한다.
    boolean owns(String token) {
        return status == OutboxStatus.PROCESSING && token.equals(leaseToken);
    }

    // Confirm된 이벤트를 PUBLISHED로 완료하고 Lease 정보를 정리한다.
    void published(Instant now) {
        status = OutboxStatus.PUBLISHED;
        publishedAt = now;
        lastFailure = null;
        releaseLease();
    }

    // 발행 실패를 PENDING과 다음 시도 시각으로 예약하고 Lease를 해제한다.
    void retry(Instant next, String failure) {
        status = OutboxStatus.PENDING;
        nextAttemptAt = next;
        lastFailure = failure;
        releaseLease();
    }

    // 완료 또는 재시도 전환 뒤 claim 소유권 필드를 비운다.
    private void releaseLease() {
        leaseToken = null;
        leaseUntil = null;
    }
}
