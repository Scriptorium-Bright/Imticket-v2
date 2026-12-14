package org.example.ticket.payment.dto;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
/** 결제 준비 대상 예약 ID이며 양수 여부를 API 경계에서 검증한다. */
public record PaymentPrepareRequest(@NotNull @Positive Long reservationId) {}
