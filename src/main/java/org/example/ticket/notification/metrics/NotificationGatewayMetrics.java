package org.example.ticket.notification.metrics;

import io.micrometer.core.instrument.MeterRegistry;
import org.springframework.stereotype.Component;

import java.util.concurrent.TimeUnit;

/** Owns HTTP and fake provider gateway measurements. */
@Component
public class NotificationGatewayMetrics {
    private final MeterRegistry registry;

    public NotificationGatewayMetrics(MeterRegistry registry) {
        this.registry = registry;
    }

    public void accepted(String channel) {
        registry.counter("notification." + channel + ".gateway.accepted").increment();
    }

    public void httpRequest(String metricPrefix, String outcome, long durationNanos) {
        registry.counter(metricPrefix + ".requests", "outcome", outcome).increment();
        registry.timer(metricPrefix + ".duration", "outcome", outcome).record(durationNanos, TimeUnit.NANOSECONDS);
    }
}
