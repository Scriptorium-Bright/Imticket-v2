package org.example.ticket.notification.gateway;

// 역할: SMS 전송 adapter와 재시도 시 외부 멱등성 지원 여부를 추상화한다.
public interface SmsGateway {
    // event ID를 멱등성 키로 사용해 전화번호에 SMS를 제출한다.
    String send(String eventId, String phoneE164, String body);

    // 구현체가 같은 논리 키 재요청의 중복 제거를 보장하지 않으면 기본적으로 false를 반환한다.
    default boolean supportsIdempotentRetry() {
        return false;
    }
}
