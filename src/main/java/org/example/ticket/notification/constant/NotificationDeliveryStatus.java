package org.example.ticket.notification.constant;

// 역할: 발송 전·처리 중·재시도·수락·실패·불명 상태를 표현한다.
public enum NotificationDeliveryStatus {
    PENDING,
    PROCESSING,
    RETRY_WAIT,
    ACCEPTED,
    FAILED,
    UNKNOWN
}
