package org.example.ticket.notification.metrics;

import io.micrometer.core.instrument.MeterRegistry;
import org.example.ticket.notification.constant.NotificationPublishOutcome;
import org.springframework.stereotype.Component;

import java.util.Locale;
import java.util.concurrent.TimeUnit;

/** Owns broker publish and confirm measurements. */
@Component
public class NotificationPublisherMetrics {
    private final MeterRegistry registry;

    public NotificationPublisherMetrics(MeterRegistry registry) {
        this.registry = registry;
    }

    public void submitted(long durationNanos) {
        registry.timer("notification.publisher.submit").record(durationNanos, TimeUnit.NANOSECONDS);
    }

    public void confirmWait(NotificationPublishOutcome outcome, long durationNanos) {
        registry.timer("notification.publisher.confirm.wait", "outcome", label(outcome))
                .record(durationNanos, TimeUnit.NANOSECONDS);
    }

    public void outcome(NotificationPublishOutcome outcome, long durationNanos) {
        registry.counter("notification.publisher.confirm", "outcome", label(outcome)).increment();
        registry.timer("notification.publisher.attempt", "outcome", label(outcome))
                .record(durationNanos, TimeUnit.NANOSECONDS);
    }

    public void returned() {
        registry.counter("notification.publisher.returned").increment();
    }

    private String label(NotificationPublishOutcome outcome) {
        return outcome.name().toLowerCase(Locale.ROOT);
    }
}
