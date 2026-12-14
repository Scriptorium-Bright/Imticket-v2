package org.example.ticket.payment.dto;
import java.time.LocalDateTime;
/** Provider 조회 결과 중 내부 주문과 대조해 신뢰할 수 있는 승인 값이다. */
public record VerifiedPayment(String providerTransactionId, String merchantOrderId,
                              Integer amount, String currency, LocalDateTime approvedAt) {}
