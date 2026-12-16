package org.example.ticket.notification.gateway;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.example.ticket.notification.metrics.NotificationGatewayMetrics;
import org.example.ticket.notification.gateway.dto.EmailMessage;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

import java.util.Map;

@Component
@ConditionalOnProperty(prefix = "notification.email", name = "gateway", havingValue = "http")
// 역할: Email 요청을 테스트 또는 실제 HTTP Provider 계약에 맞춰 전달한다.
public class HttpEmailGateway implements EmailGateway {
    private final HttpNotificationClient client;
    private final boolean idempotencySupported;

    // URL·timeout·idempotency 계약으로 공통 HTTP client를 구성한다.
    public HttpEmailGateway(ObjectMapper mapper, NotificationGatewayMetrics metrics,
                            @Value("${notification.email.http.url}") String endpoint,
                            @Value("${notification.email.http.connect-timeout-ms:2000}") long connectTimeoutMs,
                            @Value("${notification.email.http.timeout-ms:10000}") long requestTimeoutMs,
                            @Value("${notification.email.http.idempotency-supported:false}") boolean idempotencySupported) {
        client = new HttpNotificationClient(mapper, metrics, endpoint, connectTimeoutMs, requestTimeoutMs,
                "notification.email.gateway.http");
        this.idempotencySupported = idempotencySupported;
    }

    @Override
    // 논리 이벤트 ID를 provider 키로 포함해 수신자·제목·본문을 전송한다.
    public String send(EmailMessage message) {
        return client.send(message.eventId(), Map.of("eventId", message.eventId(), "to", message.recipient(),
                "subject", message.subject(), "body", message.body()));
    }

    @Override
    // 현재 Email provider 환경이 동일 키 재시도를 보장한다고 선언했는지 반환한다.
    public boolean supportsIdempotentRetry() {
        return idempotencySupported;
    }
}
