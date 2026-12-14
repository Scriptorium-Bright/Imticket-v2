package org.example.ticket.notification.event;

import java.time.Instant;
import java.util.UUID;

// 역할: 결제된 예약의 확정 사실을 Email·SMS·인앱 소비자가 공유한다.
public record ReservationConfirmedEvent(
        String eventId,
        String eventType,
        int eventVersion,
        Long reservationId,
        Long memberId,
        Instant occurredAt
) implements NotificationEvent {
    // 새 예매 확정에 고유 event ID와 버전, 발생 시각을 부여한다.
    public static ReservationConfirmedEvent create(Long reservationId, Long memberId) {
        return new ReservationConfirmedEvent(
                UUID.randomUUID().toString(),
                "RESERVATION_CONFIRMED",
                1,
                reservationId,
                memberId,
                Instant.now()
        );
    }
}
