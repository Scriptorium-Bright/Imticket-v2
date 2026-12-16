package org.example.ticket.notification.inbox;

import lombok.RequiredArgsConstructor;
import org.example.ticket.common.response.ApiResponse;
import org.example.ticket.notification.inbox.dto.InboxPageResponse;
import org.example.ticket.notification.inbox.dto.UnreadCountResponse;
import org.example.ticket.notification.inbox.service.NotificationInboxQuery;
import org.example.ticket.security.AuthenticatedMember;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/notifications")
@RequiredArgsConstructor
// 역할: 인증 회원 본인의 인앱 목록·읽지 않음·읽음 처리 API를 제공한다.
public class NotificationInboxController {
    private final NotificationInboxQuery inbox;

    @GetMapping
    // 인증 주체의 ID로 cursor 기반 알림 페이지를 조회한다.
    public ApiResponse<InboxPageResponse> list(@AuthenticationPrincipal AuthenticatedMember member,
                                               @RequestParam(required = false) Long cursor,
                                               @RequestParam(defaultValue = "20") int size) {
        return ApiResponse.success(inbox.list(member.memberId(), cursor, size));
    }

    @GetMapping("/unread-count")
    // 인증 주체의 미확인 알림 수를 조회한다.
    public ApiResponse<UnreadCountResponse> unread(@AuthenticationPrincipal AuthenticatedMember member) {
        return ApiResponse.success(new UnreadCountResponse(inbox.unread(member.memberId())));
    }

    @PatchMapping("/{id}/read")
    // 본인 알림의 읽음 상태를 idempotent하게 갱신한다.
    public ApiResponse<Void> read(@AuthenticationPrincipal AuthenticatedMember member, @PathVariable Long id) {
        inbox.markRead(member.memberId(), id);
        return ApiResponse.success(null);
    }

}
