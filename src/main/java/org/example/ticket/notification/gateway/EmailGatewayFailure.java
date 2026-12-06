package org.example.ticket.notification.gateway;

import java.time.Duration;

public final class EmailGatewayFailure extends RuntimeException {
    public enum Kind { RETRYABLE, PERMANENT, UNKNOWN }

    private final Kind kind;
    private final Duration retryAfter;

    public EmailGatewayFailure(Kind kind, String code, Duration retryAfter) {
        super(code);
        this.kind = kind;
        this.retryAfter = retryAfter;
    }

    public Kind kind() {
        return kind;
    }

    public Duration retryAfter() {
        return retryAfter;
    }
}
