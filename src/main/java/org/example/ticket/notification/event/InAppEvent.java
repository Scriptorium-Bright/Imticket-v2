package org.example.ticket.notification.event;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

public record InAppEvent(
        String eventId, Type type, Instant occurredAt, Long memberId, Long reservationId,
        Long performanceTimeId, List<Long> seatIds, Long subscriptionId, Long saleVersion,
        Long subscriptionVersion, Integer leadMinutes, Instant saleOpensAt
) implements NotificationEvent {
    public enum Type { RESERVATION_EXPIRED, REFUND_PENDING, SEATS_RELEASED, SALE_OPENING }

    @Override
    public String eventType() {
        return type.name();
    }

    @Override
    public int eventVersion() {
        return 1;
    }

    public static InAppEvent reservation(Type type, Long memberId, Long reservationId, Instant now) {
        return new InAppEvent(UUID.randomUUID().toString(), type, now, memberId, reservationId, null,
                List.of(), null, null, null, null, null);
    }

    public static InAppEvent released(Long memberId, Long reservationId, Long timeId, List<Long> seats, Instant now) {
        return new InAppEvent(UUID.randomUUID().toString(), Type.SEATS_RELEASED, now, memberId, reservationId,
                timeId, List.copyOf(seats), null, null, null, null, null);
    }

    public static InAppEvent sale(String eventId, Instant now, Long memberId, Long timeId, Long subscriptionId,
                                  long saleVersion, long subscriptionVersion, int leadMinutes, Instant opensAt) {
        return new InAppEvent(eventId, Type.SALE_OPENING, now, memberId, null, timeId, List.of(), subscriptionId,
                saleVersion, subscriptionVersion, leadMinutes, opensAt);
    }
}
