package org.example.ticket.notification.gateway;

import org.example.ticket.notification.constant.EmailFailureKind;

import java.time.Duration;

// 역할: Provider 결과의 재시도 가능·영구 실패·수락 불명을 구분한다.
public final class EmailGatewayFailure extends RuntimeException {
    private final EmailFailureKind kind;
    private final Duration retryAfter;

    // 오류 분류, provider code와 선택적 Retry-After를 상태 처리 계층에 전달한다.
    public EmailGatewayFailure(EmailFailureKind kind, String code, Duration retryAfter) {
        super(code);
        this.kind = kind;
        this.retryAfter = retryAfter;
    }

    // 오류를 자동 재시도 판단에 사용할 분류로 반환한다.
    public EmailFailureKind kind() {
        return kind;
    }

    // Provider가 지정한 재시도 대기 기간을 반환한다.
    public Duration retryAfter() {
        return retryAfter;
    }
}
