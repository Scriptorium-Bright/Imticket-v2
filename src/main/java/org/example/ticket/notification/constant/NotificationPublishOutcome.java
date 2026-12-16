package org.example.ticket.notification.constant;

/** RabbitMQ 발행 경계의 확정 결과다. */
public enum NotificationPublishOutcome {
    ACK,
    RETURNED,
    NACK,
    TIMEOUT,
    SEND_ERROR,
    CONFIRM_ERROR
}
