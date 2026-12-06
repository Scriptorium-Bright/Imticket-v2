package org.example.ticket.notification.gateway;

import io.micrometer.core.instrument.MeterRegistry;
import lombok.RequiredArgsConstructor;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

@Component
@RequiredArgsConstructor
@ConditionalOnProperty(prefix = "notification.sms", name = "gateway", havingValue = "fake", matchIfMissing = true)
public class FakeSmsGateway implements SmsGateway {
    private final MeterRegistry metrics;

    @Override
    public String send(String eventId, String phoneE164, String body) {
        metrics.counter("notification.sms.gateway.accepted").increment();
        return "fake-sms-" + eventId;
    }
}
