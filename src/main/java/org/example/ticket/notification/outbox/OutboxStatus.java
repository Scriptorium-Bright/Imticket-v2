package org.example.ticket.notification.outbox;

// 역할: Outbox 발행의 대기·임대·완료 상태를 표현한다.
public enum OutboxStatus {
    PENDING, PROCESSING, PUBLISHED
}
