package org.example.ticket.notification.outbox;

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

    ReservationConfirmedEvent event() {
        return new ReservationConfirmedEvent(eventId, eventType, eventVersion, reservationId, memberId, occurredAt);
    }

    void claim(String token, Instant until) {
        status = OutboxStatus.PROCESSING;
        leaseToken = token;
        leaseUntil = until;
        nextAttemptAt = null;
        attempts++;
    }

    boolean owns(String token) {
        return status == OutboxStatus.PROCESSING && token.equals(leaseToken);
    }

    void published(Instant now) {
        status = OutboxStatus.PUBLISHED;
        publishedAt = now;
        lastFailure = null;
        releaseLease();
    }

    void retry(Instant next, String failure) {
        status = OutboxStatus.PENDING;
        nextAttemptAt = next;
        lastFailure = failure;
        releaseLease();
    }

    private void releaseLease() {
        leaseToken = null;
        leaseUntil = null;
    }
}
