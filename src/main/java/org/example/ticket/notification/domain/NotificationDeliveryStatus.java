package org.example.ticket.notification.domain;

public enum NotificationDeliveryStatus {
    PENDING,
    PROCESSING,
    RETRY_WAIT,
    ACCEPTED,
    FAILED,
    UNKNOWN
}
