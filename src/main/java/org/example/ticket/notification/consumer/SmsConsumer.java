package org.example.ticket.notification.consumer;

import com.rabbitmq.client.Channel;
import lombok.RequiredArgsConstructor;
import org.example.ticket.notification.event.ReservationConfirmedEvent;
import org.example.ticket.notification.service.NotificationDeliveryService;
import org.springframework.amqp.core.Message;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

import java.io.IOException;

@Component
@RequiredArgsConstructor
@ConditionalOnProperty(name = "notification.enabled", havingValue = "true", matchIfMissing = true)
public class SmsConsumer {
    private final NotificationDeliveryService deliveryService;

    @RabbitListener(queues = "${notification.sms.queue}", concurrency = "1")
    public void onMessage(ReservationConfirmedEvent event, Message message, Channel channel) throws IOException {
        ConsumerAcknowledgement.process(message, channel, () -> deliveryService.deliverSms(event));
    }
}
