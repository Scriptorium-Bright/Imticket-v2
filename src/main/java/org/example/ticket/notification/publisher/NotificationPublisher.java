package org.example.ticket.notification.publisher;

import lombok.RequiredArgsConstructor;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.rabbit.connection.CorrelationData;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.amqp.core.MessageDeliveryMode;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.lang.NonNull;
import org.springframework.stereotype.Component;
import org.example.ticket.notification.constant.NotificationPublishOutcome;
import org.example.ticket.notification.event.InAppEvent;
import org.example.ticket.notification.event.NotificationEvent;
import org.example.ticket.notification.metrics.NotificationPublisherMetrics;

import java.time.Duration;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

@Component
@RequiredArgsConstructor
@ConditionalOnProperty(name = "notification.enabled", havingValue = "true", matchIfMissing = true)
// 역할: 이벤트를 durable AMQP 메시지로 발행하고 confirm·return 결과를 구분한다.
public class NotificationPublisher {
    private static final Logger log = LoggerFactory.getLogger(NotificationPublisher.class);

    private final RabbitTemplate rabbitTemplate;
    private final NotificationPublisherMetrics metrics;

    @Value("${notification.exchange}")
    private String exchange;

    @Value("${notification.outbox.routing-key:${notification.routing-key}}")
    private String routingKey;

    @Value("${notification.in-app.routing-key}")
    private String inAppRoutingKey;

    // 이벤트 타입에 맞는 업무 routing key를 선택해 공통 발행 경로로 전달한다.
    public CompletableFuture<NotificationPublishOutcome> publish(NotificationEvent event, Duration confirmTimeout) {
        return publishTo(event, exchange, event instanceof InAppEvent ? inAppRoutingKey : routingKey, confirmTimeout);
    }

    // persistent 메시지를 보내고 mandatory Return, Confirm, timeout, 제출 오류를 비동기 결과로 분류한다.
    public CompletableFuture<NotificationPublishOutcome> publishTo(NotificationEvent event, String exchange, String routingKey,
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
            metrics.submitted(submitted - started);
            return correlation.getFuture().copy().orTimeout(confirmTimeout.toMillis(), TimeUnit.MILLISECONDS)
                    .handle((confirm, error) -> {
                        NotificationPublishOutcome outcome = getOutcome(confirm, error, correlation);
                        metrics.confirmWait(outcome, System.nanoTime() - submitted);
                        recordOutcome(outcome, started);
                        return outcome;
                    });
        } catch (RuntimeException exception) {
            log.warn("Notification publish submission failed: eventId={}, cause={}",
                    event.eventId(), exception.getClass().getSimpleName());
            recordOutcome(NotificationPublishOutcome.SEND_ERROR, started);
            return CompletableFuture.completedFuture(NotificationPublishOutcome.SEND_ERROR);
        }
    }

    @NonNull
    private static NotificationPublishOutcome getOutcome(CorrelationData.Confirm confirm, Throwable error,
                                                         CorrelationData correlation) {
        NotificationPublishOutcome outcome;
        if (error != null) {
            outcome = (error instanceof TimeoutException || error.getCause() instanceof TimeoutException)
                    ? NotificationPublishOutcome.TIMEOUT : NotificationPublishOutcome.CONFIRM_ERROR;
        } else if (correlation.getReturned() != null) {
            outcome = NotificationPublishOutcome.RETURNED;
        } else {
            outcome = confirm.isAck() ? NotificationPublishOutcome.ACK : NotificationPublishOutcome.NACK;
        }
        return outcome;
    }

    // 발행 결과별 counter와 전체 제출부터 확인까지의 시간을 기록한다.
    private void recordOutcome(NotificationPublishOutcome outcome, long started) {
        metrics.outcome(outcome, System.nanoTime() - started);
    }
}
