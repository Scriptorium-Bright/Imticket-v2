package org.example.ticket.reservation.controller;

import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.example.ticket.common.response.ApiResponse;
import org.example.ticket.reservation.dto.*;
import org.example.ticket.reservation.service.ReservationBookingService;
import org.example.ticket.reservation.service.ReservationQueryService;
import org.example.ticket.security.AuthenticatedMember;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

/** 예매 생성·조회 HTTP 계약을 회원 인증 정보와 애플리케이션 서비스에 연결한다. */
@RestController
@RequestMapping("/api/reservations")
@RequiredArgsConstructor
public class ReservationController {
    private final ReservationBookingService bookingService;
    private final ReservationQueryService queryService;

    /** 요청 멱등 키와 좌석 선택을 전달해 좌석 선점 트랜잭션을 시작한다. */
    @PostMapping("/pre-reserve")
    public ApiResponse<ReservationResponse> preReserve(
            @AuthenticationPrincipal AuthenticatedMember member,
            @RequestHeader("Idempotency-Key") String idempotencyKey,
            @Valid @RequestBody ReservationRequest request
    ) {
        return ApiResponse.success(bookingService.preReserve(member.memberId(), idempotencyKey, request));
    }

    /** 로그인 회원이 소유한 예약의 상세 상태와 좌석 정보를 조회한다. */
    @GetMapping("/{reservationId}")
    public ApiResponse<ReservationDetailResponse> detail(
            @AuthenticationPrincipal AuthenticatedMember member,
            @PathVariable Long reservationId
    ) {
        return ApiResponse.success(queryService.find(member.memberId(), reservationId));
    }
}
