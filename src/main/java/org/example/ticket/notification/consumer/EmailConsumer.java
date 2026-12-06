package org.example.ticket.notification.consumer;

import com.rabbitmq.client.Channel;
import lombok.RequiredArgsConstructor;
import org.example.ticket.notification.event.ReservationConfirmedEvent;
import org.example.ticket.notification.service.NotificationDeliveryService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.core.Message;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

import java.io.IOException;

@Component
@RequiredArgsConstructor
@ConditionalOnProperty(name = "notification.enabled", havingValue = "true", matchIfMissing = true)
public class EmailConsumer {
    private static final Logger log = LoggerFactory.getLogger(EmailConsumer.class);
    private final NotificationDeliveryService deliveryService;

    // Equal bounds override the shared factory's maximum as well as its initial count.
    @RabbitListener(queues = "${notification.queue}",
            concurrency = "${notification.email.confirmation-concurrency}-${notification.email.confirmation-concurrency}")
    @RabbitListener(queues = "${notification.email.bulk.queue}",
            concurrency = "${notification.email.bulk.concurrency}-${notification.email.bulk.concurrency}")
    public void onMessage(ReservationConfirmedEvent event, Message message, Channel channel) throws IOException {
        long deliveryTag = message.getMessageProperties().getDeliveryTag();
        if (Boolean.TRUE.equals(message.getMessageProperties().getRedelivered())) {
            deliveryService.recordRedelivery();
        }
        try {
            deliveryService.deliver(event);
        } catch (RuntimeException exception) {
            log.error("Email delivery state could not be persisted: eventId={}", event.eventId(), exception);
            try {
                Thread.sleep(1000);
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
            }
            channel.basicNack(deliveryTag, false, true);
            return;
        }
        acknowledge(event, deliveryTag, channel);
    }

    private void acknowledge(ReservationConfirmedEvent event, long deliveryTag, Channel channel) throws IOException {
        log.debug("Acknowledging email event: eventId={}", event.eventId());
        channel.basicAck(deliveryTag, false);
    }
}
