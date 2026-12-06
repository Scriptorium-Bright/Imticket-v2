package org.example.ticket.notification.gateway;

import com.fasterxml.jackson.databind.ObjectMapper;
import io.micrometer.core.instrument.MeterRegistry;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

import java.util.Map;

@Component
@ConditionalOnProperty(prefix = "notification.email", name = "gateway", havingValue = "http")
public class HttpEmailGateway implements EmailGateway {
    private final HttpNotificationClient client;
    private final boolean idempotencySupported;

    public HttpEmailGateway(ObjectMapper mapper, MeterRegistry metrics,
                            @Value("${notification.email.http.url}") String endpoint,
                            @Value("${notification.email.http.connect-timeout-ms:2000}") long connectTimeoutMs,
                            @Value("${notification.email.http.timeout-ms:10000}") long requestTimeoutMs,
                            @Value("${notification.email.http.idempotency-supported:false}") boolean idempotencySupported) {
        client = new HttpNotificationClient(mapper, metrics, endpoint, connectTimeoutMs, requestTimeoutMs,
                "notification.email.gateway.http");
        this.idempotencySupported = idempotencySupported;
    }

    @Override
    public String send(EmailMessage message) {
        return client.send(message.eventId(), Map.of("eventId", message.eventId(), "to", message.recipient(),
                "subject", message.subject(), "body", message.body()));
    }

    @Override
    public boolean supportsIdempotentRetry() {
        return idempotencySupported;
    }
}
