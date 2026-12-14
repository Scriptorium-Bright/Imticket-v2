package org.example.ticket.reservation.service;

import lombok.RequiredArgsConstructor;
import org.example.ticket.notification.event.InAppEvent;
import org.example.ticket.notification.outbox.OutboxWriter;
import org.example.ticket.reservation.domain.Reservation;
import org.example.ticket.seat.domain.Seat;
import org.example.ticket.seat.domain.SeatStatus;
import org.springframework.stereotype.Component;

import java.time.Instant;
import java.util.List;

/** 예약 만료와 좌석 반환, 인앱 이벤트를 호출자 transaction에서 함께 커밋한다. */
@Component
@RequiredArgsConstructor
public class ReservationExpiryTransition {
    private final OutboxWriter outbox;

    /** 잠긴 예약과 좌석을 만료·반환하고 예약 상태 및 알림 Outbox를 한 transaction에 기록한다. */
    public void expire(Reservation reservation, List<Seat> seats) {
        Instant now = Instant.now();
        var released = seats.stream().filter(seat -> seat.getStatus() == SeatStatus.LOCKED).toList();
        reservation.expire();
        released.forEach(Seat::release);
        Long memberId = reservation.getMember().getId();
        outbox.enqueue(InAppEvent.reservation(InAppEvent.Type.RESERVATION_EXPIRED, memberId,
                reservation.getId(), now), null);
        if (!released.isEmpty()) {
            // A single reservation belongs to one performance time.
            outbox.enqueue(InAppEvent.released(memberId, reservation.getId(),
                    released.getFirst().getPerformanceTime().getId(),
                    released.stream().map(Seat::getId).toList(), now), null);
        }
    }
}
