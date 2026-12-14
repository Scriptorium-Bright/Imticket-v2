package org.example.ticket.payment.dto;
import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
/** PortOne 결제 응답의 승인 총액 필드다. */
@JsonIgnoreProperties(ignoreUnknown = true)
public record PortOneAmount(Integer total) {}
