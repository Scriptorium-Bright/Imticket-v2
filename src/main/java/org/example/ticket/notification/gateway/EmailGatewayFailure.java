package org.example.ticket.notification.gateway;

import java.time.Duration;

// 역할: Provider 결과의 재시도 가능·영구 실패·수락 불명을 구분한다.
public final class EmailGatewayFailure extends RuntimeException {
    // 재시도 여부는 provider 결과가 확정적인지와 멱등성 계약을 함께 보고 결정한다.
    public enum Kind { RETRYABLE, PERMANENT, UNKNOWN }

    private final Kind kind;
    private final Duration retryAfter;

    // 오류 분류, provider code와 선택적 Retry-After를 상태 처리 계층에 전달한다.
    public EmailGatewayFailure(Kind kind, String code, Duration retryAfter) {
        super(code);
        this.kind = kind;
        this.retryAfter = retryAfter;
    }

    // 오류를 자동 재시도 판단에 사용할 분류로 반환한다.
    public Kind kind() {
        return kind;
    }

    // Provider가 지정한 재시도 대기 기간을 반환한다.
    public Duration retryAfter() {
        return retryAfter;
    }
}
