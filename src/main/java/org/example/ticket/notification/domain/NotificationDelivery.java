package org.example.ticket.notification.domain;

import org.example.ticket.notification.constant.NotificationDeliveryStatus;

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
// 역할: event·channel·recipient 조합의 발송 진행 및 외부 부작용 상태를 표현한다.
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

    // event와 채널, 수신자 조합의 새로운 PENDING 작업을 만든다.
    private NotificationDelivery(String eventId, String channel, String recipientId) {
        this.eventId = eventId;
        this.channel = channel;
        this.recipientId = recipientId;
        this.status = NotificationDeliveryStatus.PENDING;
    }

    // 외부 발송 전에 영속화할 신규 채널 작업을 생성한다.
    public static NotificationDelivery pending(String eventId, String channel, String recipientId) {
        return new NotificationDelivery(eventId, channel, recipientId);
    }

    // 이벤트 payload, Provider 멱등성 보장 여부, 연락처 revision을 함께 고정한다.
    public void attachPayload(String payload, boolean idempotentProvider, Long contactRevision) {
        eventPayload = payload;
        this.idempotentProvider = idempotentProvider;
        this.contactRevision = contactRevision;
    }

    // 외부 호출 시도를 PROCESSING으로 전환하고 시도 수를 올린 뒤 Lease를 설정한다.
    public void claimSend(String token, Instant leaseExpiresAt) {
        status = NotificationDeliveryStatus.PROCESSING;
        attempts = attempts == null ? 1 : attempts + 1;
        claim(token, leaseExpiresAt);
    }

    // 기존 due 작업 또는 DLQ 처리를 특정 consumer token에 임대한다.
    public void claim(String token, Instant leaseExpiresAt) {
        leaseToken = token;
        nextActionAt = leaseExpiresAt;
    }

    // Provider 수락 여부를 확인할 수 없는 시도가 있었음을 상태에 보존한다.
    public void noteAmbiguousAttempt() {
        ambiguous = true;
    }

    // Provider가 수락한 작업을 ACCEPTED로 완료하고 실패·불명·DLQ 플래그를 정리한다.
    public void markAccepted(String providerMessageId) {
        status = NotificationDeliveryStatus.ACCEPTED;
        this.providerMessageId = providerMessageId;
        failureType = null;
        ambiguous = false;
        finishDeadLetter();
    }

    // retry·UNKNOWN·FAILED 등 후속 처리를 상태와 시각, 원인 코드로 저장한다.
    public void defer(NotificationDeliveryStatus status, Instant nextActionAt,
                      String failure, boolean deadLetterPending) {
        this.status = status;
        this.failureType = failure;
        this.nextActionAt = nextActionAt;
        this.deadLetterPending = deadLetterPending;
        leaseToken = null;
    }

    // DLQ publish 이후 작업 Lease와 보류 상태를 지운다.
    public void finishDeadLetter() {
        deadLetterPending = false;
        nextActionAt = null;
        leaseToken = null;
    }

    @PrePersist
    // 최초 insert 때 생성·수정 시각을 같은 기준 시각으로 설정한다.
    void initializeTimestamps() {
        Instant now = Instant.now();
        createdAt = now;
        updatedAt = now;
    }

    @PreUpdate
    // 이후 상태 전이 update의 관측 시각을 갱신한다.
    void updateTimestamp() {
        updatedAt = Instant.now();
    }
}
