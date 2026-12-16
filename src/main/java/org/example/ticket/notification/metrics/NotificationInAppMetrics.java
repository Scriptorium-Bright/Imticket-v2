package org.example.ticket.notification.metrics;

import io.micrometer.core.instrument.MeterRegistry;
import org.springframework.stereotype.Component;

/** Owns in-app fan-out measurements. */
@Component
public class NotificationInAppMetrics {
    private final MeterRegistry registry;

    public NotificationInAppMetrics(MeterRegistry registry) {
        this.registry = registry;
    }

    public void recordSeatFanout(Runnable operation) {
        registry.timer("notification.in-app.seat-fanout").record(operation);
    }
}
