package org.example.ticket.notification.outbox.dto;

import org.example.ticket.notification.event.NotificationEvent;

/** Claim transaction이 커밋된 뒤 relay가 발행과 완료 기록에 사용하는 자료다. */
public record OutboxClaim(NotificationEvent event, String token, long attempts, boolean reclaimed) {
}
