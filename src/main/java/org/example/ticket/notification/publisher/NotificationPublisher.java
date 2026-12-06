package org.example.ticket.notification.publisher;

import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import lombok.RequiredArgsConstructor;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.rabbit.connection.CorrelationData;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.amqp.core.MessageDeliveryMode;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;
import org.example.ticket.notification.event.InAppEvent;
import org.example.ticket.notification.event.NotificationEvent;

import java.time.Duration;
import java.util.Locale;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

@Component
@RequiredArgsConstructor
@ConditionalOnProperty(name = "notification.enabled", havingValue = "true", matchIfMissing = true)
public class NotificationPublisher {
    public enum Outcome { ACK, RETURNED, NACK, TIMEOUT, SEND_ERROR, CONFIRM_ERROR }

    private static final Logger log = LoggerFactory.getLogger(NotificationPublisher.class);

    private final RabbitTemplate rabbitTemplate;
    private final MeterRegistry meterRegistry;

    @Value("${notification.exchange}")
    private String exchange;

    @Value("${notification.outbox.routing-key:${notification.routing-key}}")
    private String routingKey;

    @Value("${notification.in-app.routing-key}")
    private String inAppRoutingKey;

    public CompletableFuture<Outcome> publish(NotificationEvent event, Duration confirmTimeout) {
        return publishTo(event, exchange, event instanceof InAppEvent ? inAppRoutingKey : routingKey, confirmTimeout);
    }

    public CompletableFuture<Outcome> publishTo(NotificationEvent event, String exchange, String routingKey,
                                                Duration confirmTimeout) {
        log.debug("Notification publish requested: eventId={} occurredAtMs={}",
                event.eventId(), event.occurredAt().toEpochMilli());
        CorrelationData correlation = new CorrelationData();
        long started = System.nanoTime();
        try {
            rabbitTemplate.convertAndSend(exchange, routingKey, event, message -> {
                var properties = message.getMessageProperties();
                properties.setMessageId(event.eventId());
                properties.setCorrelationId(event.eventId());
                properties.setDeliveryMode(MessageDeliveryMode.PERSISTENT);
                properties.setHeader("eventId", event.eventId());
                properties.setHeader("eventType", event.eventType());
                properties.setHeader("eventVersion", event.eventVersion());
                return message;
            }, correlation);
            long submitted = System.nanoTime();
            meterRegistry.timer("notification.publisher.submit")
                    .record(submitted - started, TimeUnit.NANOSECONDS);
            return correlation.getFuture().copy().orTimeout(confirmTimeout.toMillis(), TimeUnit.MILLISECONDS)
                    .handle((confirm, error) -> {
                        Outcome outcome;
                        if (error != null) {
                            outcome = (error instanceof TimeoutException || error.getCause() instanceof TimeoutException)
                                    ? Outcome.TIMEOUT : Outcome.CONFIRM_ERROR;
                        } else if (correlation.getReturned() != null) {
                            outcome = Outcome.RETURNED;
                        } else {
                            outcome = confirm.isAck() ? Outcome.ACK : Outcome.NACK;
                        }
                        meterRegistry.timer("notification.publisher.confirm.wait", "outcome",
                                        outcome.name().toLowerCase(Locale.ROOT))
                                .record(System.nanoTime() - submitted, TimeUnit.NANOSECONDS);
                        recordOutcome(outcome, started);
                        return outcome;
                    });
        } catch (RuntimeException exception) {
            log.warn("Notification publish submission failed: eventId={}, cause={}",
                    event.eventId(), exception.getClass().getSimpleName());
            recordOutcome(Outcome.SEND_ERROR, started);
            return CompletableFuture.completedFuture(Outcome.SEND_ERROR);
        }
    }

    private void recordOutcome(Outcome outcome, long started) {
        String label = outcome.name().toLowerCase(Locale.ROOT);
        Counter.builder("notification.publisher.confirm").tag("outcome", label).register(meterRegistry).increment();
        meterRegistry.timer("notification.publisher.attempt", "outcome", label)
                .record(System.nanoTime() - started, TimeUnit.NANOSECONDS);
    }
}
