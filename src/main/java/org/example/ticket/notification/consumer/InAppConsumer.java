package org.example.ticket.notification.consumer;

import com.rabbitmq.client.Channel;
import io.micrometer.core.instrument.MeterRegistry;
import lombok.RequiredArgsConstructor;
import org.example.ticket.notification.event.InAppEvent;
import org.example.ticket.notification.event.ReservationConfirmedEvent;
import org.example.ticket.notification.inbox.InAppNotifications;
import org.springframework.amqp.core.Message;
import org.springframework.amqp.rabbit.annotation.RabbitHandler;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

import java.io.IOException;

@Component
@RequiredArgsConstructor
@ConditionalOnProperty(name = "notification.enabled", havingValue = "true", matchIfMissing = true)
@RabbitListener(queues = "${notification.in-app.queue}", concurrency = "1")
public class InAppConsumer {
    private final InAppNotifications notifications;
    private final MeterRegistry metrics;

    @RabbitHandler
    public void onConfirmed(ReservationConfirmedEvent event, Message message, Channel channel) throws IOException {
        ConsumerAcknowledgement.process(message, channel, () -> notifications.confirmed(event));
    }

    @RabbitHandler
    public void onInAppEvent(InAppEvent event, Message message, Channel channel) throws IOException {
        ConsumerAcknowledgement.process(message, channel, () -> {
            switch (event.type()) {
                case RESERVATION_EXPIRED, REFUND_PENDING -> notifications.reservationStatus(event);
                case SALE_OPENING -> notifications.saleOpening(event);
                case SEATS_RELEASED -> metrics.timer("notification.in-app.seat-fanout").record(() -> fanOut(event));
            }
        });
    }

    private void fanOut(InAppEvent event) {
        long cursor = 0;
        do {
            cursor = notifications.releasedPage(event, cursor);
        } while (cursor != 0);
    }
}
