package org.example.ticket.notification.gateway;

public interface EmailGateway {
    String send(EmailMessage message);

    default boolean supportsIdempotentRetry() {
        return false;
    }
}
