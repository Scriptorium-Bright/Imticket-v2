package org.example.ticket.payment.dto;
/** Provider 검증 요청과 결제창 생성에 필요한 서버 측 주문 기준 값이다. */
public record PaymentAuthorization(Long orderId, Long reservationId, String merchantOrderId,
                                   Integer amount, String currency) {}
