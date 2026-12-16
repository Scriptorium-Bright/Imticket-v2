package org.example.ticket.reservation.service;

import org.example.ticket.notification.constant.InAppNotificationType;

import lombok.RequiredArgsConstructor;
import org.example.ticket.notification.event.InAppEvent;
import org.example.ticket.notification.outbox.OutboxWriter;
import org.example.ticket.reservation.domain.Reservation;
import org.example.ticket.seat.cache.SeatMapCache;
import org.example.ticket.seat.cache.SeatWriteBack;
import org.example.ticket.seat.domain.Seat;
import org.example.ticket.seat.constant.SeatStatus;
import org.springframework.stereotype.Component;

import java.time.Instant;
import java.util.List;

/** 예약 만료와 좌석 반환, 인앱 이벤트를 호출자 transaction에서 함께 커밋한다. */
@Component
@RequiredArgsConstructor
public class ReservationExpiryTransition {
    private final OutboxWriter outbox;
    private final SeatMapCache seatMapCache;
    private final SeatWriteBack writeBack;

    /** 잠긴 예약과 좌석을 만료·반환하고 예약 상태 및 알림 Outbox를 한 transaction에 기록한다. */
    public void expire(Reservation reservation, List<Seat> seats) {
        Instant now = Instant.now();
        var released = writeBack.heldSeats(seats);
        reservation.expire();
        if (!writeBack.enabled()) {
            released.forEach(Seat::release);
        }
        Long memberId = reservation.getMember().getId();
        outbox.enqueue(InAppEvent.reservation(InAppNotificationType.RESERVATION_EXPIRED, memberId,
                reservation.getId(), now), null);
        if (!released.isEmpty()) {
            // A single reservation belongs to one performance time.
            Long performanceTimeId = released.getFirst().getPerformanceTime().getId();
            writeBack.enqueue(performanceTimeId, released, SeatStatus.AVAILABLE);
            seatMapCache.seatsChangedAfterCommit(performanceTimeId, released, false);
            outbox.enqueue(InAppEvent.released(memberId, reservation.getId(),
                    performanceTimeId,
                    released.stream().map(Seat::getId).toList(), now), null);
        }
    }
}
