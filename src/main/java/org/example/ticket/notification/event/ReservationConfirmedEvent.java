package org.example.ticket.notification.event;

import java.time.Instant;
import java.util.UUID;

public record ReservationConfirmedEvent(
        String eventId,
        String eventType,
        int eventVersion,
        Long reservationId,
        Long memberId,
        Instant occurredAt
) implements NotificationEvent {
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
