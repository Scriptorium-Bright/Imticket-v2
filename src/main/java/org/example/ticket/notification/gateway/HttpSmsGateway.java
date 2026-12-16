package org.example.ticket.notification.gateway;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.example.ticket.notification.metrics.NotificationGatewayMetrics;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

import java.util.Map;

@Component
@ConditionalOnProperty(prefix = "notification.sms", name = "gateway", havingValue = "http")
// 역할: SMS 요청을 HTTP Provider adapter로 전달하고 멱등성 설정을 노출한다.
public class HttpSmsGateway implements SmsGateway {
    private final HttpNotificationClient client;
    private final boolean idempotencySupported;

    // SMS endpoint와 timeout을 구성하고 provider idempotency 선언을 저장한다.
    public HttpSmsGateway(ObjectMapper mapper, NotificationGatewayMetrics metrics,
                          @Value("${notification.sms.http.url}") String endpoint,
                          @Value("${notification.sms.http.timeout-ms}") long requestTimeoutMs,
                          @Value("${notification.sms.http.idempotency-supported}") boolean idempotencySupported) {
        client = new HttpNotificationClient(mapper, metrics, endpoint, 2000, requestTimeoutMs,
                "notification.sms.gateway.http");
        this.idempotencySupported = idempotencySupported;
    }

    @Override
    // event ID를 idempotency key로 보내고 phone/body를 provider에 전달한다.
    public String send(String eventId, String phoneE164, String body) {
        return client.send(eventId, Map.of("eventId", eventId, "to", phoneE164, "body", body));
    }

    @Override
    // 현재 SMS provider 환경이 동일 키 재시도를 보장한다고 선언했는지 반환한다.
    public boolean supportsIdempotentRetry() {
        return idempotencySupported;
    }
}
