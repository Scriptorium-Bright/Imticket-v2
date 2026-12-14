package org.example.ticket.seat.controller;

import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.example.ticket.common.response.ApiResponse;
import org.example.ticket.seat.dto.SeatResponse;
import org.example.ticket.seat.dto.SeatSelectionRequest;
import org.example.ticket.seat.dto.SeatSelectionSummaryResponse;
import org.example.ticket.seat.repository.SeatRepository;
import org.example.ticket.seat.service.SeatSelectionService;
import org.springframework.web.bind.annotation.*;

import java.util.List;

/** 좌석 배치 조회와 선택 확인 API를 제공한다. 실제 선점은 예약 API에서 처리한다. */
@RestController
@RequestMapping("/api/seats")
@RequiredArgsConstructor
public class SeatController {
    private final SeatRepository seatRepository;
    private final SeatSelectionService seatSelectionService;

    /** 한 회차 좌석의 현재 상태를 조회해 좌석 지도 응답을 만든다. */
    @GetMapping("/{performanceTimeId}")
    public ApiResponse<List<SeatResponse>> seatMap(@PathVariable Long performanceTimeId) {
        return ApiResponse.success(seatRepository.findSeatMap(performanceTimeId));
    }

    /** 선택 좌석의 회차 소속·중복 여부를 확인해 가격 요약을 반환한다. */
    @PostMapping("/selection-summary")
    public ApiResponse<SeatSelectionSummaryResponse> selectionSummary(
            @Valid @RequestBody SeatSelectionRequest request
    ) {
        return ApiResponse.success(seatSelectionService.summarize(request));
    }
}
