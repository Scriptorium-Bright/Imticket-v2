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
// 역할: 인증 회원 본인의 인앱 목록·읽지 않음·읽음 처리 API를 제공한다.
class NotificationInboxController {
    private final NotificationInboxQuery inbox;

    @GetMapping
    // 인증 주체의 ID로 cursor 기반 알림 페이지를 조회한다.
    ApiResponse<InboxPage> list(@AuthenticationPrincipal AuthenticatedMember member,
                                @RequestParam(required = false) Long cursor,
                                @RequestParam(defaultValue = "20") int size) {
        return ApiResponse.success(inbox.list(member.memberId(), cursor, size));
    }

    @GetMapping("/unread-count")
    // 인증 주체의 미확인 알림 수를 조회한다.
    ApiResponse<UnreadCount> unread(@AuthenticationPrincipal AuthenticatedMember member) {
        return ApiResponse.success(new UnreadCount(inbox.unread(member.memberId())));
    }

    @PatchMapping("/{id}/read")
    // 본인 알림의 읽음 상태를 idempotent하게 갱신한다.
    ApiResponse<Void> read(@AuthenticationPrincipal AuthenticatedMember member, @PathVariable Long id) {
        inbox.markRead(member.memberId(), id);
        return ApiResponse.success(null);
    }

    // 현재 반환 페이지와 다음 조회 시 사용할 exclusive cursor를 담는다.
    record InboxPage(List<InboxItem> items, Long nextCursor) {}
    // 인증 회원에게 표시할 읽지 않은 알림의 총 개수다.
    record UnreadCount(long count) {}

    // 저장 entity를 외부 API에서 사용할 읽기 전용 목록 형태로 제한한다.
    record InboxItem(Long id, String type, String title, String body, Long reservationId,
                     Long performanceTimeId, Instant saleOpensAt, Instant createdAt, Instant readAt) {
        // entity가 아닌 API 목록 계약에 필요한 필드만 반환 DTO로 복사한다.
        static InboxItem from(NotificationInbox entry) {
            return new InboxItem(entry.getId(), entry.getType(), entry.getTitle(), entry.getBody(),
                    entry.getReservationId(), entry.getPerformanceTimeId(), entry.getSaleOpensAt(),
                    entry.getCreatedAt(), entry.getReadAt());
        }
    }
}

@Service
@RequiredArgsConstructor
// 역할: cursor 조회와 읽음 변경의 소유권 및 입력 범위를 검증한다.
class NotificationInboxQuery {
    private final NotificationInboxRepository repository;

    @Transactional(readOnly = true)
    // size/cursor를 제한하고 다음 페이지 판정용으로 size+1개를 읽는다.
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
    // 인증 회원의 읽지 않은 Inbox 행 수를 반환한다.
    public long unread(Long memberId) {
        return repository.countByMemberIdAndReadAtIsNull(memberId);
    }

    @Transactional
    // 본인 행을 갱신하고 다른 회원 소유 또는 없는 ID는 404로 처리한다.
    public void markRead(Long memberId, Long id) {
        if (repository.markRead(id, memberId, Instant.now()) == 0 && !repository.existsByIdAndMemberId(id, memberId)) {
            throw new BusinessException(HttpStatus.NOT_FOUND, "NOTIFICATION_NOT_FOUND", "알림을 찾을 수 없습니다.");
        }
    }
}
