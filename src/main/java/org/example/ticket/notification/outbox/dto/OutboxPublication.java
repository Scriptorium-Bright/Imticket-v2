package org.example.ticket.notification.outbox.dto;

import org.example.ticket.notification.constant.NotificationPublishOutcome;

import java.util.concurrent.CompletableFuture;

/** Outbox claim과 비동기 broker 발행 결과를 연결한다. */
public record OutboxPublication(OutboxClaim claim, CompletableFuture<NotificationPublishOutcome> result) {
}
