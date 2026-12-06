package org.example.ticket.notification.domain;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Index;
import jakarta.persistence.PrePersist;
import jakarta.persistence.PreUpdate;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

import java.time.Instant;

@Entity
@Table(name = "notification_delivery", indexes = @Index(
        name = "idx_notification_delivery_due", columnList = "next_action_at,id"
), uniqueConstraints = @UniqueConstraint(
        name = "uk_notification_event_channel_recipient",
        columnNames = {"event_id", "channel", "recipient_id"}
))
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class NotificationDelivery {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "event_id", nullable = false, length = 36)
    private String eventId;

    @Column(nullable = false, length = 20)
    private String channel;

    @Column(name = "recipient_id", nullable = false, length = 254)
    private String recipientId;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private NotificationDeliveryStatus status;

    @Column(name = "failure_type", length = 128)
    private String failureType;

    @Column(name = "event_payload", length = 2048)
    private String eventPayload;

    private Integer attempts;

    @Column(name = "lease_token", length = 36)
    private String leaseToken;

    @Column(name = "next_action_at")
    private Instant nextActionAt;

    @Column(name = "dead_letter_pending")
    private Boolean deadLetterPending;

    private Boolean ambiguous;

    @Column(name = "idempotent_provider")
    private Boolean idempotentProvider;
    private Long contactRevision;

    @Column(name = "provider_message_id", length = 255)
    private String providerMessageId;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    private NotificationDelivery(String eventId, String channel, String recipientId) {
        this.eventId = eventId;
        this.channel = channel;
        this.recipientId = recipientId;
        this.status = NotificationDeliveryStatus.PENDING;
    }

    public static NotificationDelivery pending(String eventId, String channel, String recipientId) {
        return new NotificationDelivery(eventId, channel, recipientId);
    }

    public void attachPayload(String payload, boolean idempotentProvider, Long contactRevision) {
        eventPayload = payload;
        this.idempotentProvider = idempotentProvider;
        this.contactRevision = contactRevision;
    }

    public void claimSend(String token, Instant leaseExpiresAt) {
        status = NotificationDeliveryStatus.PROCESSING;
        attempts = attempts == null ? 1 : attempts + 1;
        claim(token, leaseExpiresAt);
    }

    public void claim(String token, Instant leaseExpiresAt) {
        leaseToken = token;
        nextActionAt = leaseExpiresAt;
    }

    public void noteAmbiguousAttempt() {
        ambiguous = true;
    }

    public void markAccepted(String providerMessageId) {
        status = NotificationDeliveryStatus.ACCEPTED;
        this.providerMessageId = providerMessageId;
        failureType = null;
        ambiguous = false;
        finishDeadLetter();
    }

    public void defer(NotificationDeliveryStatus status, Instant nextActionAt,
                      String failure, boolean deadLetterPending) {
        this.status = status;
        this.failureType = failure;
        this.nextActionAt = nextActionAt;
        this.deadLetterPending = deadLetterPending;
        leaseToken = null;
    }

    public void finishDeadLetter() {
        deadLetterPending = false;
        nextActionAt = null;
        leaseToken = null;
    }

    @PrePersist
    void initializeTimestamps() {
        Instant now = Instant.now();
        createdAt = now;
        updatedAt = now;
    }

    @PreUpdate
    void updateTimestamp() {
        updatedAt = Instant.now();
    }
}
