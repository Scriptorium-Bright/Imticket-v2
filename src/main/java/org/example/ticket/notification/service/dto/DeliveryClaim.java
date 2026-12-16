package org.example.ticket.notification.service.dto;

import org.example.ticket.notification.event.ReservationConfirmedEvent;

/** DB transaction이 claim한 뒤 외부 전송 계층에 넘기는 Lease 자료다. */
public record DeliveryClaim(Long id, String token, String recipient, Long contactRevision,
                            ReservationConfirmedEvent event, int attempts, boolean deadLetter,
                            boolean idempotentProvider) {
}
