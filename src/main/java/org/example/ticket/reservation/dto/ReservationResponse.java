package org.example.ticket.reservation.dto;

import org.example.ticket.reservation.domain.Reservation;
import org.example.ticket.reservation.constant.ReservationStatus;

import java.time.LocalDateTime;

/** 좌석 선점 직후 클라이언트에 반환하는 예약 식별자·금액·상태·결제 기한이다. */
public record ReservationResponse(
        Long id,
        String reservationCode,
        Integer totalPrice,
        ReservationStatus status,
        LocalDateTime expiredAt
) {
    /** JPA 엔티티를 API 응답 값으로 분리해 필요한 예약 필드만 노출한다. */
    public static ReservationResponse from(Reservation reservation) {
        return new ReservationResponse(
                reservation.getId(),
                reservation.getReservationCode(),
                reservation.getTotalPrice(),
                reservation.getStatus(),
                reservation.getExpiredAt()
        );
    }
}
