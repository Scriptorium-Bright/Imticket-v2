package org.example.ticket.reservation.dto;

import org.example.ticket.reservation.domain.Reservation;
import org.example.ticket.reservation.constant.ReservationStatus;
import org.example.ticket.seat.dto.SeatResponse;

import java.time.LocalDateTime;
import java.util.List;

/** 본인 예약 상세와 좌석 표시 정보를 담는 읽기 API 응답이다. */
public record ReservationDetailResponse(
        Long id,
        String reservationCode,
        Integer totalPrice,
        ReservationStatus status,
        LocalDateTime expiredAt,
        List<SeatResponse> seats
) {
    /** 좌석 목록을 불변 복사해 조회 결과가 응답 생성 뒤 바뀌지 않게 한다. */
    public static ReservationDetailResponse of(Reservation reservation, List<SeatResponse> seats) {
        return new ReservationDetailResponse(
                reservation.getId(),
                reservation.getReservationCode(),
                reservation.getTotalPrice(),
                reservation.getStatus(),
                reservation.getExpiredAt(),
                List.copyOf(seats)
        );
    }
}
