package org.example.ticket.notification.metrics;

import io.micrometer.core.instrument.MeterRegistry;
import org.example.ticket.notification.constant.NotificationChannel;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.time.Instant;
import java.util.Locale;
import java.util.function.Supplier;

/** Owns delivery intake, database access and channel outcome metrics. */
@Component
public class NotificationDeliveryMetrics {
    private final MeterRegistry registry;

    public NotificationDeliveryMetrics(MeterRegistry registry) {
        this.registry = registry;
    }

    public void receivedAge(Instant occurredAt, Instant receivedAt, NotificationChannel channel, String kind) {
        registry.timer("notification.consumer.received.age", tags(channel, kind))
                .record(Duration.between(occurredAt, receivedAt));
    }

    public <T> T contactLookup(NotificationChannel channel, String kind, Supplier<T> lookup) {
        return registry.timer("notification.consumer.contact", tags(channel, kind)).record(lookup);
    }

    public <T> T receive(NotificationChannel channel, String kind, Supplier<T> operation) {
        return registry.timer("notification.consumer.receive", tags(channel, kind)).record(operation);
    }

    public void intakeDuration(NotificationChannel channel, String kind, Duration duration) {
        registry.timer("notification.consumer.intake", tags(channel, kind)).record(duration);
    }

    public <T> T deliveryLookup(String channel, Supplier<T> operation) {
        return registry.timer("notification.consumer.delivery.lookup", "channel", channel).record(operation);
    }

    public <T> T deliveryInsert(String channel, Supplier<T> operation) {
        return registry.timer("notification.consumer.delivery.insert", "channel", channel).record(operation);
    }

    public void deliveryOutcome(NotificationChannel channel, String outcome) {
        registry.counter("notification." + channel.name().toLowerCase(Locale.ROOT) + ".delivery",
                "outcome", outcome).increment();
    }

    private String[] tags(NotificationChannel channel, String kind) {
        return new String[]{"channel", channel.name(), "kind", kind};
    }
}
