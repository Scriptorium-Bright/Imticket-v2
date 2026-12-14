package org.example.ticket.notification.gateway;

import com.fasterxml.jackson.databind.ObjectMapper;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.time.Instant;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.Map;

import static org.example.ticket.notification.gateway.EmailGatewayFailure.Kind.*;

// 역할: Email·SMS HTTP adapter가 공유하는 timeout·오류·Retry-After 처리기다.
final class HttpNotificationClient {
    private static final Logger log = LoggerFactory.getLogger(HttpNotificationClient.class);

    private final ObjectMapper objectMapper;
    private final MeterRegistry meterRegistry;
    private final URI endpoint;
    private final HttpClient httpClient;
    private final Duration requestTimeout;
    private final String metricPrefix;

    // HTTP endpoint와 연결·요청 timeout을 준비한다.
    HttpNotificationClient(ObjectMapper objectMapper, MeterRegistry meterRegistry, String endpoint,
                           long connectTimeoutMs, long requestTimeoutMs, String metricPrefix) {
        this.objectMapper = objectMapper;
        this.meterRegistry = meterRegistry;
        this.endpoint = URI.create(endpoint);
        this.httpClient = HttpClient.newBuilder()
                .connectTimeout(Duration.ofMillis(connectTimeoutMs))
                .build();
        this.requestTimeout = Duration.ofMillis(requestTimeoutMs);
        this.metricPrefix = metricPrefix;
    }

    // JSON 요청을 전송하고 HTTP code, Retry-After, timeout/응답 유실을 provider outcome으로 매핑한다.
    String send(String eventId, Map<String, String> message) {
        Timer.Sample sample = Timer.start(meterRegistry);
        String outcome = "failed";
        try {
            byte[] payload = objectMapper.writeValueAsBytes(message);
            HttpRequest request = HttpRequest.newBuilder(endpoint)
                    .timeout(requestTimeout)
                    .header("Content-Type", "application/json")
                    .header("Idempotency-Key", eventId)
                    .POST(HttpRequest.BodyPublishers.ofByteArray(payload))
                    .build();
            HttpResponse<Void> response = httpClient.send(request, HttpResponse.BodyHandlers.discarding());
            if (response.statusCode() < 200 || response.statusCode() >= 300) {
                throw failure(response);
            }
            outcome = "accepted";
            log.debug("HTTP notification gateway accepted event: eventId={}, status={}",
                    eventId, response.statusCode());
            return response.headers().firstValue("X-Provider-Message-Id").orElse(null);
        } catch (InterruptedException exception) {
            Thread.currentThread().interrupt();
            throw new EmailGatewayFailure(UNKNOWN, "HTTP_INTERRUPTED", null);
        } catch (IOException exception) {
            throw new EmailGatewayFailure(UNKNOWN, exception.getClass().getSimpleName(), null);
        } finally {
            count(outcome);
            sample.stop(Timer.builder(metricPrefix + ".duration")
                    .tag("outcome", outcome)
                    .register(meterRegistry));
        }
    }

    // 429/408/5xx/기타 4xx를 retryable·unknown·permanent로 구분한다.
    private EmailGatewayFailure failure(HttpResponse<Void> response) {
        int status = response.statusCode();
        var kind = switch (status) {
            case 429 -> RETRYABLE;
            case 408 -> UNKNOWN;
            default -> status >= 500 ? UNKNOWN : PERMANENT;
        };
        Duration retryAfter = response.headers().firstValue("Retry-After")
                .map(HttpNotificationClient::parseRetryAfter).orElse(null);
        return new EmailGatewayFailure(kind, "HTTP_" + status, retryAfter);
    }

    // delta-seconds와 RFC 1123 날짜를 지원하고 잘못된 값은 미지정으로 처리한다.
    private static Duration parseRetryAfter(String value) {
        try {
            return Duration.ofSeconds(Math.max(0, Long.parseLong(value.trim())));
        } catch (NumberFormatException notDeltaSeconds) {
            try {
                Duration delay = Duration.between(Instant.now(),
                        ZonedDateTime.parse(value, DateTimeFormatter.RFC_1123_DATE_TIME).toInstant());
                return delay.isNegative() ? Duration.ZERO : delay;
            } catch (DateTimeParseException invalidDate) {
                return null;
            }
        }
    }

    // 요청 outcome별 저카디널리티 HTTP Gateway counter를 기록한다.
    private void count(String outcome) {
        Counter.builder(metricPrefix + ".requests")
                .tag("outcome", outcome)
                .register(meterRegistry)
                .increment();
    }
}
