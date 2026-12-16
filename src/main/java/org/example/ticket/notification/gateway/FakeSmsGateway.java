package org.example.ticket.notification.gateway;

import lombok.RequiredArgsConstructor;
import org.example.ticket.notification.metrics.NotificationGatewayMetrics;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

@Component
@RequiredArgsConstructor
@ConditionalOnProperty(prefix = "notification.sms", name = "gateway", havingValue = "fake", matchIfMissing = true)
// 역할: 외부 발송 없이 SMS 수락 계측을 제공하는 테스트 adapter다.
public class FakeSmsGateway implements SmsGateway {
    private final NotificationGatewayMetrics metrics;

    @Override
    // 외부 네트워크 없이 SMS accepted counter를 기록하고 테스트 ID를 반환한다.
    public String send(String eventId, String phoneE164, String body) {
        metrics.accepted("sms");
        return "fake-sms-" + eventId;
    }
}
