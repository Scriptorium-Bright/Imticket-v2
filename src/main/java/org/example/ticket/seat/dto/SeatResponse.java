package org.example.ticket.seat.dto;
import org.example.ticket.seat.constant.SeatStatus;
import org.example.ticket.venue.constant.SeatGrade;
/** 좌석 지도와 예약 상세에서 사용하는 좌석 표시·가격·재고 상태 값이다. */
public record SeatResponse(Long id, String section, Integer rowNumber, Integer seatNumber,
                           SeatGrade grade, Integer price, SeatStatus status) {}
