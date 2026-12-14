package org.example.ticket.reservation.dto;

import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;

import java.util.List;

/** 예매 회차와 요청 좌석 목록이며 각 식별자의 유효성은 Bean Validation으로 검사한다. */
public record ReservationRequest(
        @NotNull @Positive Long performanceTimeId,
        @NotEmpty List<@NotNull @Positive Long> seatIds
) {}
