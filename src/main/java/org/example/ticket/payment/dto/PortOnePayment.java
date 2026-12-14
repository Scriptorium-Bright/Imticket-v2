package org.example.ticket.payment.dto;
import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import java.time.OffsetDateTime;
/** PortOne 결제 조회 응답에서 승인 여부와 거래·금액 정보를 읽는 매핑 DTO다. */
@JsonIgnoreProperties(ignoreUnknown = true)
public record PortOnePayment(String status, String id, String transactionId,
                             PortOneAmount amount, String currency, OffsetDateTime paidAt) {}
