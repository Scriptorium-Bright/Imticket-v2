package org.example.ticket.notification.gateway;

import com.fasterxml.jackson.databind.ObjectMapper;
import io.micrometer.core.instrument.MeterRegistry;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

import java.util.Map;

@Component
@ConditionalOnProperty(prefix = "notification.sms", name = "gateway", havingValue = "http")
public class HttpSmsGateway implements SmsGateway {
    private final HttpNotificationClient client;
    private final boolean idempotencySupported;

    public HttpSmsGateway(ObjectMapper mapper, MeterRegistry metrics,
                          @Value("${notification.sms.http.url}") String endpoint,
                          @Value("${notification.sms.http.timeout-ms}") long requestTimeoutMs,
                          @Value("${notification.sms.http.idempotency-supported}") boolean idempotencySupported) {
        client = new HttpNotificationClient(mapper, metrics, endpoint, 2000, requestTimeoutMs,
                "notification.sms.gateway.http");
        this.idempotencySupported = idempotencySupported;
    }

    @Override
    public String send(String eventId, String phoneE164, String body) {
        return client.send(eventId, Map.of("eventId", eventId, "to", phoneE164, "body", body));
    }

    @Override
    public boolean supportsIdempotentRetry() {
        return idempotencySupported;
    }
}
