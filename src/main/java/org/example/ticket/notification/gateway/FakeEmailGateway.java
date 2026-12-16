package org.example.ticket.notification.gateway;

import org.example.ticket.notification.constant.EmailFailureKind;

import lombok.RequiredArgsConstructor;
import org.example.ticket.notification.metrics.NotificationGatewayMetrics;
import org.example.ticket.notification.gateway.dto.EmailMessage;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

@Component
@RequiredArgsConstructor
@ConditionalOnProperty(prefix = "notification.email", name = "gateway", havingValue = "fake", matchIfMissing = true)
// 역할: 외부 발송 없이 지연·실패 조건과 수락 계측을 제공하는 테스트 adapter다.
public class FakeEmailGateway implements EmailGateway {
    private static final Logger log = LoggerFactory.getLogger(FakeEmailGateway.class);

    private final NotificationGatewayMetrics metrics;

    @Value("${notification.email.fake-delay-ms:0}")
    private long delayMs;

    @Value("${notification.email.fake-fail:false}")
    private boolean fail;

    @Override
    // 설정된 지연/실패를 재현하고 성공이면 테스트 수락 지표를 기록한다.
    public String send(EmailMessage message) {
        if (delayMs > 0) {
            try {
                Thread.sleep(delayMs);
            } catch (InterruptedException exception) {
                Thread.currentThread().interrupt();
                throw new IllegalStateException("Fake email gateway was interrupted.", exception);
            }
        }
        if (fail) {
            throw new EmailGatewayFailure(EmailFailureKind.PERMANENT, "FAKE_FAILURE", null);
        }
        metrics.accepted("email");
        log.info("Fake email accepted: eventId={}", message.eventId());
        return null;
    }
}
