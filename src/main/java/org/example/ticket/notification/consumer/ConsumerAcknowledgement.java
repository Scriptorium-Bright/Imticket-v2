package org.example.ticket.notification.consumer;

import com.rabbitmq.client.Channel;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.core.Message;

import java.io.IOException;

// 역할: consumer 작업 성공 후에만 ACK하고 처리 예외는 broker 재전달로 남긴다.
final class ConsumerAcknowledgement {
    private static final Logger log = LoggerFactory.getLogger(ConsumerAcknowledgement.class);

    // 정적 처리 도구의 인스턴스화를 막는다.
    private ConsumerAcknowledgement() {}

    // 성공 작업만 수동 ACK하고 예외는 잠시 대기한 뒤 requeue NACK한다.
    static void process(Message message, Channel channel, Runnable work) throws IOException {
        long deliveryTag = message.getMessageProperties().getDeliveryTag();
        try {
            work.run();
        } catch (RuntimeException exception) {
            log.error("Notification consumer could not persist work: eventId={}",
                    message.getMessageProperties().getMessageId(), exception);
            try {
                Thread.sleep(1000);
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
            }
            channel.basicNack(deliveryTag, false, true);
            return;
        }
        channel.basicAck(deliveryTag, false);
    }
}
