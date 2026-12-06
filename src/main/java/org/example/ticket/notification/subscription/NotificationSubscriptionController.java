package org.example.ticket.notification.subscription;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;
import lombok.RequiredArgsConstructor;
import org.example.ticket.common.exception.BusinessException;
import org.example.ticket.common.response.ApiResponse;
import org.example.ticket.member.domain.MemberRole;
import org.example.ticket.security.AuthenticatedMember;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

import java.time.Instant;

@RestController
@RequestMapping("/api/notifications/performance-times")
@RequiredArgsConstructor
class NotificationSubscriptionController {
    private final NotificationSubscriptionService subscriptions;

    @PutMapping("/{timeId}/subscriptions/{type}")
    ApiResponse<Void> subscribe(@AuthenticationPrincipal AuthenticatedMember member, @PathVariable Long timeId,
                                @PathVariable NotificationSubscription.Type type,
                                @RequestParam(defaultValue = "0") int leadMinutes) {
        subscriptions.update(member.memberId(), timeId, type, leadMinutes, true);
        return ApiResponse.success(null);
    }

    @DeleteMapping("/{timeId}/subscriptions/{type}")
    ApiResponse<Void> unsubscribe(@AuthenticationPrincipal AuthenticatedMember member, @PathVariable Long timeId,
                                  @PathVariable NotificationSubscription.Type type,
                                  @RequestParam(defaultValue = "0") int leadMinutes) {
        subscriptions.update(member.memberId(), timeId, type, leadMinutes, false);
        return ApiResponse.success(null);
    }

    @PutMapping("/{timeId}/sale-opening")
    ApiResponse<Void> setSaleOpening(@AuthenticationPrincipal AuthenticatedMember member, @PathVariable Long timeId,
                                     @Valid @RequestBody SaleOpening request) {
        if (member.role() != MemberRole.ORGANIZER) {
            throw new BusinessException(HttpStatus.FORBIDDEN, "ORGANIZER_REQUIRED", "공연 주최자만 판매 시각을 설정할 수 있습니다.");
        }
        subscriptions.reschedule(timeId, request.saleOpensAt());
        return ApiResponse.success(null);
    }

    record SaleOpening(@NotNull Instant saleOpensAt) {}
}
