package org.example.ticket.payment.dto;
import jakarta.validation.constraints.NotBlank;
/** Provider 결제 내역을 조회할 외부 결제 식별자를 전달한다. */
public record PaymentVerifyRequest(@NotBlank String providerPaymentId) {}
