package org.example.ticket.payment.controller;

import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.example.ticket.common.response.ApiResponse;
import org.example.ticket.payment.dto.*;
import org.example.ticket.payment.service.*;
import org.example.ticket.security.AuthenticatedMember;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

/** 결제 준비와 Provider 검증 요청을 인증 회원 기준 서비스로 연결한다. */
@RestController
@RequestMapping("/api/payments")
@RequiredArgsConstructor
public class PaymentController {
    private final PaymentPreparationService preparationService;
    private final PaymentVerificationService verificationService;

    /** 멱등 키를 포함한 결제 준비 요청을 주문 생성 서비스로 전달한다. */
    @PostMapping("/prepare")
    public ApiResponse<PaymentPrepareResponse> prepare(
            @AuthenticationPrincipal AuthenticatedMember member,
            @RequestHeader("Idempotency-Key") String idempotencyKey,
            @Valid @RequestBody PaymentPrepareRequest request
    ) {
        return ApiResponse.success(preparationService.prepare(member.memberId(), idempotencyKey, request));
    }

    /** 외부 결제 식별자를 검증하고 주문·예약 반영을 시작한다. */
    @PostMapping("/{paymentOrderId}/verify")
    public ApiResponse<PaymentVerificationResponse> verify(
            @AuthenticationPrincipal AuthenticatedMember member,
            @PathVariable Long paymentOrderId,
            @Valid @RequestBody PaymentVerifyRequest request
    ) {
        return ApiResponse.success(verificationService.verify(member.memberId(), paymentOrderId, request));
    }
}
