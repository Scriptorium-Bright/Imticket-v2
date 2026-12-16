package org.example.ticket.notification.inbox.dto;

import java.util.List;

/** 현재 알림 페이지와 다음 조회에 사용할 exclusive cursor다. */
public record InboxPageResponse(List<InboxItemResponse> items, Long nextCursor) {
}
