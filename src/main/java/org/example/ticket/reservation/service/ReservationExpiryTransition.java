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

@Component
@RequiredArgsConstructor
public class ReservationExpiryTransition {
    private final OutboxWriter outbox;

    // Called with the reservation and its seats locked in the enclosing transaction.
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
