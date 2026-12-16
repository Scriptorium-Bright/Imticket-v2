package org.example.ticket.notification.consumer;

import com.rabbitmq.client.Channel;
import lombok.RequiredArgsConstructor;
import org.example.ticket.notification.event.InAppEvent;
import org.example.ticket.notification.event.ReservationConfirmedEvent;
import org.example.ticket.notification.inbox.InAppNotifications;
import org.example.ticket.notification.metrics.NotificationInAppMetrics;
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
// 역할: 확정·상태·좌석 반환·판매 시작 이벤트를 인앱 알림 저장 경로로 전달한다.
public class InAppConsumer {
    private final InAppNotifications notifications;
    private final NotificationInAppMetrics metrics;

    @RabbitHandler
    // 예매 확정 이벤트의 인앱 저장 결과에 따라 전달을 ACK한다.
    public void onConfirmed(ReservationConfirmedEvent event, Message message, Channel channel) throws IOException {
        ConsumerAcknowledgement.process(message, channel, () -> notifications.confirmed(event));
    }

    @RabbitHandler
    // 상태, 판매, 좌석 반환 event type을 알림함 처리기에 분기한다.
    public void onInAppEvent(InAppEvent event, Message message, Channel channel) throws IOException {
        ConsumerAcknowledgement.process(message, channel, () -> {
            switch (event.type()) {
                case RESERVATION_EXPIRED, REFUND_PENDING -> notifications.reservationStatus(event);
                case SALE_OPENING -> notifications.saleOpening(event);
                case SEATS_RELEASED -> metrics.recordSeatFanout(() -> fanOut(event));
            }
        });
    }

    // 좌석 반환 구독자를 cursor 페이지로 끝까지 나누어 처리한다.
    private void fanOut(InAppEvent event) {
        long cursor = 0;
        do {
            cursor = notifications.releasedPage(event, cursor);
        } while (cursor != 0);
    }
}
