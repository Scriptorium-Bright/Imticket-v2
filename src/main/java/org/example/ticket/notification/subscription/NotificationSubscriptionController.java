package org.example.ticket.notification.subscription;

import org.example.ticket.notification.constant.NotificationSubscriptionType;

import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.example.ticket.common.exception.BusinessException;
import org.example.ticket.common.response.ApiResponse;
import org.example.ticket.member.constant.MemberRole;
import org.example.ticket.notification.subscription.dto.SaleOpeningRequest;
import org.example.ticket.security.AuthenticatedMember;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/notifications/performance-times")
@RequiredArgsConstructor
// 역할: 회원 구독 변경과 주최자 판매 시작 시각 변경 API를 제공한다.
public class NotificationSubscriptionController {
    private final NotificationSubscriptionService subscriptions;

    @PutMapping("/{timeId}/subscriptions/{type}")
    // 인증 회원을 지정한 알림 종류와 leadMinutes로 활성화한다.
    public ApiResponse<Void> subscribe(@AuthenticationPrincipal AuthenticatedMember member, @PathVariable Long timeId,
                                       @PathVariable NotificationSubscriptionType type,
                                       @RequestParam(defaultValue = "0") int leadMinutes) {
        subscriptions.update(member.memberId(), timeId, type, leadMinutes, true);
        return ApiResponse.success(null);
    }

    @DeleteMapping("/{timeId}/subscriptions/{type}")
    // 인증 회원의 해당 구독 종류를 비활성화한다.
    public ApiResponse<Void> unsubscribe(@AuthenticationPrincipal AuthenticatedMember member, @PathVariable Long timeId,
                                         @PathVariable NotificationSubscriptionType type,
                                         @RequestParam(defaultValue = "0") int leadMinutes) {
        subscriptions.update(member.memberId(), timeId, type, leadMinutes, false);
        return ApiResponse.success(null);
    }

    @PutMapping("/{timeId}/sale-opening")
    // 주최자 역할을 확인하고 회차 판매 시각 및 예약 알림을 갱신한다.
    public ApiResponse<Void> setSaleOpening(@AuthenticationPrincipal AuthenticatedMember member, @PathVariable Long timeId,
                                            @Valid @RequestBody SaleOpeningRequest request) {
        if (member.role() != MemberRole.ORGANIZER) {
            throw new BusinessException(HttpStatus.FORBIDDEN, "ORGANIZER_REQUIRED", "공연 주최자만 판매 시각을 설정할 수 있습니다.");
        }
        subscriptions.reschedule(timeId, request.saleOpensAt());
        return ApiResponse.success(null);
    }
}
