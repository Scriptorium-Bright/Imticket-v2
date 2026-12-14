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
// 역할: 확정 Email과 대량 Email queue를 각각의 concurrency로 소비한다.
public class EmailConsumer {
    private static final Logger log = LoggerFactory.getLogger(EmailConsumer.class);
    private final NotificationDeliveryService deliveryService;

    // Equal bounds override the shared factory's maximum as well as its initial count.
    @RabbitListener(queues = "${notification.queue}",
            concurrency = "${notification.email.confirmation-concurrency}-${notification.email.confirmation-concurrency}")
    @RabbitListener(queues = "${notification.email.bulk.queue}",
            concurrency = "${notification.email.bulk.concurrency}-${notification.email.bulk.concurrency}")
    // 중복 수신을 기록하고 상태 저장이 끝난 뒤 ACK하며 예외는 RabbitMQ에 재전달시킨다.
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

    // Email consumer가 처리한 delivery tag를 개별 ACK한다.
    private void acknowledge(ReservationConfirmedEvent event, long deliveryTag, Channel channel) throws IOException {
        log.debug("Acknowledging email event: eventId={}", event.eventId());
        channel.basicAck(deliveryTag, false);
    }
}
