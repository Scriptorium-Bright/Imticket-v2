package org.example.ticket.reservation.repository.projection;

/** 만료 batch에서 예약과 반환 대상 좌석을 연결하는 projection이다. */
public interface SeatLinkProjection {
    Long getReservationId();
    Long getSeatId();
}
