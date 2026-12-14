package org.example.ticket.seat.dto;

import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;

import java.util.List;

/** 결제 전 선택한 회차와 좌석 ID 목록을 전달하는 API 요청이다. */
public record SeatSelectionRequest(
        @NotNull @Positive Long performanceTimeId,
        @NotEmpty List<@NotNull @Positive Long> seatIds
) {}
