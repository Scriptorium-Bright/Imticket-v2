package org.example.ticket.notification.inbox.service;

import lombok.RequiredArgsConstructor;
import org.example.ticket.common.exception.BusinessException;
import org.example.ticket.notification.inbox.NotificationInbox;
import org.example.ticket.notification.inbox.NotificationInboxRepository;
import org.example.ticket.notification.inbox.dto.InboxItemResponse;
import org.example.ticket.notification.inbox.dto.InboxPageResponse;
import org.springframework.data.domain.PageRequest;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;

/** cursor 범위와 소유권을 검증하고 알림함 조회·읽음 처리를 맡는다. */
@Service
@RequiredArgsConstructor
public class NotificationInboxQuery {
    private final NotificationInboxRepository repository;

    @Transactional(readOnly = true)
    public InboxPageResponse list(Long memberId, Long cursor, int size) {
        if (size < 1 || size > 100 || cursor != null && cursor < 1) {
            throw new BusinessException(HttpStatus.BAD_REQUEST, "INVALID_INBOX_PAGE", "알림 목록 조회 범위를 확인해 주세요.");
        }
        var page = PageRequest.of(0, size + 1);
        var rows = cursor == null ? repository.findByMemberIdOrderByIdDesc(memberId, page)
                : repository.findByMemberIdAndIdLessThanOrderByIdDesc(memberId, cursor, page);
        Long next = rows.size() > size ? rows.get(size - 1).getId() : null;
        var items = rows.stream().limit(size)
                .map(NotificationInboxQuery::toResponse)
                .toList();
        return new InboxPageResponse(items, next);
    }

    @Transactional(readOnly = true)
    public long unread(Long memberId) {
        return repository.countByMemberIdAndReadAtIsNull(memberId);
    }

    @Transactional
    public void markRead(Long memberId, Long id) {
        if (repository.markRead(id, memberId, Instant.now()) == 0 && !repository.existsByIdAndMemberId(id, memberId)) {
            throw new BusinessException(HttpStatus.NOT_FOUND, "NOTIFICATION_NOT_FOUND", "알림을 찾을 수 없습니다.");
        }
    }

    private static InboxItemResponse toResponse(NotificationInbox entry) {
        return new InboxItemResponse(entry.getId(), entry.getType(), entry.getTitle(), entry.getBody(),
                entry.getReservationId(), entry.getPerformanceTimeId(), entry.getSaleOpensAt(),
                entry.getCreatedAt(), entry.getReadAt());
    }
}
