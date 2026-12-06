package org.example.ticket.notification.gateway;

public interface SmsGateway {
    String send(String eventId, String phoneE164, String body);

    default boolean supportsIdempotentRetry() {
        return false;
    }
}
