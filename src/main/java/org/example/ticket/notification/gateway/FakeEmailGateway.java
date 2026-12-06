package org.example.ticket.notification.gateway;

import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import lombok.RequiredArgsConstructor;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

@Component
@RequiredArgsConstructor
@ConditionalOnProperty(prefix = "notification.email", name = "gateway", havingValue = "fake", matchIfMissing = true)
public class FakeEmailGateway implements EmailGateway {
    private static final Logger log = LoggerFactory.getLogger(FakeEmailGateway.class);

    private final MeterRegistry meterRegistry;

    @Value("${notification.email.fake-delay-ms:0}")
    private long delayMs;

    @Value("${notification.email.fake-fail:false}")
    private boolean fail;

    @Override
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
            throw new EmailGatewayFailure(EmailGatewayFailure.Kind.PERMANENT, "FAKE_FAILURE", null);
        }
        Counter.builder("notification.email.gateway.accepted")
                .register(meterRegistry)
                .increment();
        log.info("Fake email accepted: eventId={}", message.eventId());
        return null;
    }
}
