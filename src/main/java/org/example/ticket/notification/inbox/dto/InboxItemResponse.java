package org.example.ticket.notification.inbox.dto;

import java.time.Instant;

/** 알림함에서 한 알림의 공개 필드만 반환한다. */
public record InboxItemResponse(Long id, String type, String title, String body, Long reservationId,
                                Long performanceTimeId, Instant saleOpensAt, Instant createdAt, Instant readAt) {
}
