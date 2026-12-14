package org.example.ticket.seat.dto;

import java.util.List;

/** 선택 검증 후 회차와 좌석 합계를 돌려주는 API 응답이다. */
public record SeatSelectionSummaryResponse(
        Long performanceTimeId,
        List<SeatResponse> seats,
        Integer totalPrice
) {
    /** 좌석 가격 합계와 목록을 구성해 선택 검증 결과를 만든다. */
    public static SeatSelectionSummaryResponse of(Long performanceTimeId, List<SeatResponse> seats) {
        return new SeatSelectionSummaryResponse(
                performanceTimeId,
                List.copyOf(seats),
                seats.stream().mapToInt(SeatResponse::price).sum()
        );
    }
}
