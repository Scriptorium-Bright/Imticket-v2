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
// 역할: SMS queue에서 이벤트를 처리한 뒤 DB 결과에 따라 수동 ACK한다.
public class SmsConsumer {
    private final NotificationDeliveryService deliveryService;

    @RabbitListener(queues = "${notification.sms.queue}", concurrency = "1")
    // SMS 작업을 공통 수동 ACK helper에 위임해 DB 처리가 끝난 뒤 broker 확인을 보낸다.
    public void onMessage(ReservationConfirmedEvent event, Message message, Channel channel) throws IOException {
        ConsumerAcknowledgement.process(message, channel, () -> deliveryService.deliverSms(event));
    }
}
