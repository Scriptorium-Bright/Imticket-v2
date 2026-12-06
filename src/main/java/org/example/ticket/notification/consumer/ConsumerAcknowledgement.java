package org.example.ticket.notification.consumer;

import com.rabbitmq.client.Channel;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.core.Message;

import java.io.IOException;

final class ConsumerAcknowledgement {
    private static final Logger log = LoggerFactory.getLogger(ConsumerAcknowledgement.class);

    private ConsumerAcknowledgement() {}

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
