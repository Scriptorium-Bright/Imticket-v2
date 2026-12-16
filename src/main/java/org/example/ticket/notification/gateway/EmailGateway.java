package org.example.ticket.notification.gateway;

import org.example.ticket.notification.gateway.dto.EmailMessage;

// 역할: Email 전송 adapter와 재시도 시 외부 멱등성 지원 여부를 추상화한다.
public interface EmailGateway {
    // 논리 Email 요청을 provider에 제출하고 provider가 수락한 경우 식별자를 반환한다.
    String send(EmailMessage message);

    // 구현체가 같은 논리 키 재요청의 중복 제거를 보장하지 않으면 기본적으로 false를 반환한다.
    default boolean supportsIdempotentRetry() {
        return false;
    }
}
