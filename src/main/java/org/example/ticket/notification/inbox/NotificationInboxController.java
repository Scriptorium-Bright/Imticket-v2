package org.example.ticket.notification.inbox;

import lombok.RequiredArgsConstructor;
import org.example.ticket.common.exception.BusinessException;
import org.example.ticket.common.response.ApiResponse;
import org.example.ticket.security.AuthenticatedMember;
import org.springframework.data.domain.PageRequest;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

import java.time.Instant;
import java.util.List;

@RestController
@RequestMapping("/api/notifications")
@RequiredArgsConstructor
class NotificationInboxController {
    private final NotificationInboxQuery inbox;

    @GetMapping
    ApiResponse<InboxPage> list(@AuthenticationPrincipal AuthenticatedMember member,
                                @RequestParam(required = false) Long cursor,
                                @RequestParam(defaultValue = "20") int size) {
        return ApiResponse.success(inbox.list(member.memberId(), cursor, size));
    }

    @GetMapping("/unread-count")
    ApiResponse<UnreadCount> unread(@AuthenticationPrincipal AuthenticatedMember member) {
        return ApiResponse.success(new UnreadCount(inbox.unread(member.memberId())));
    }

    @PatchMapping("/{id}/read")
    ApiResponse<Void> read(@AuthenticationPrincipal AuthenticatedMember member, @PathVariable Long id) {
        inbox.markRead(member.memberId(), id);
        return ApiResponse.success(null);
    }

    record InboxPage(List<InboxItem> items, Long nextCursor) {}
    record UnreadCount(long count) {}

    record InboxItem(Long id, String type, String title, String body, Long reservationId,
                     Long performanceTimeId, Instant saleOpensAt, Instant createdAt, Instant readAt) {
        static InboxItem from(NotificationInbox entry) {
            return new InboxItem(entry.getId(), entry.getType(), entry.getTitle(), entry.getBody(),
                    entry.getReservationId(), entry.getPerformanceTimeId(), entry.getSaleOpensAt(),
                    entry.getCreatedAt(), entry.getReadAt());
        }
    }
}

@Service
@RequiredArgsConstructor
class NotificationInboxQuery {
    private final NotificationInboxRepository repository;

    @Transactional(readOnly = true)
    public NotificationInboxController.InboxPage list(Long memberId, Long cursor, int size) {
        if (size < 1 || size > 100 || cursor != null && cursor < 1) {
            throw new BusinessException(HttpStatus.BAD_REQUEST, "INVALID_INBOX_PAGE", "알림 목록 조회 범위를 확인해 주세요.");
        }
        var page = PageRequest.of(0, size + 1);
        var rows = cursor == null ? repository.findByMemberIdOrderByIdDesc(memberId, page)
                : repository.findByMemberIdAndIdLessThanOrderByIdDesc(memberId, cursor, page);
        Long next = rows.size() > size ? rows.get(size - 1).getId() : null;
        return new NotificationInboxController.InboxPage(rows.stream().limit(size)
                .map(NotificationInboxController.InboxItem::from).toList(), next);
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
}
