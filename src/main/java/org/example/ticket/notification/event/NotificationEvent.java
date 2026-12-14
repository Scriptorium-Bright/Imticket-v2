package org.example.ticket.notification.event;

import java.time.Instant;

// 역할: Outbox와 RabbitMQ가 공통으로 사용하는 이벤트 식별 계약이다.
public interface NotificationEvent {
    // 재전달 및 여러 channel의 논리 작업을 연결하는 불변 식별자를 반환한다.
    String eventId();
    // Rabbit routing과 consumer의 업무 분기에 사용하는 이벤트 종류를 반환한다.
    String eventType();
    // 저장 payload의 호환성을 판단하는 schema 버전을 반환한다.
    int eventVersion();
    // 지연 및 E2E 관측의 기준이 되는 도메인 발생 시각을 반환한다.
    Instant occurredAt();
}
