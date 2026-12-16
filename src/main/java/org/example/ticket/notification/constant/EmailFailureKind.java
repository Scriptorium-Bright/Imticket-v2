package org.example.ticket.notification.constant;

/** 외부 이메일·문자 제공자 응답의 재시도 분류다. */
public enum EmailFailureKind {
    RETRYABLE,
    PERMANENT,
    UNKNOWN
}
