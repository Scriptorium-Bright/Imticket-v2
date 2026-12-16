package org.example.ticket.notification.subscription.dto;

import jakarta.validation.constraints.NotNull;

import java.time.Instant;

/** 주최자가 판매 시작 시각을 변경할 때 보내는 요청이다. */
public record SaleOpeningRequest(@NotNull Instant saleOpensAt) {
}
