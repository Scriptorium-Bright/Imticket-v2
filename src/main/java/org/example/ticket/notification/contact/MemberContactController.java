package org.example.ticket.notification.contact;

import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.example.ticket.common.response.ApiResponse;
import org.example.ticket.notification.contact.MemberContactService;
import org.example.ticket.notification.contact.dto.ContactRequest;
import org.example.ticket.notification.contact.dto.ContactStatusResponse;
import org.example.ticket.security.AuthenticatedMember;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/notifications/contact")
@RequiredArgsConstructor
// 역할: 인증 회원 본인의 Email·SMS 연락처와 동의 설정 API를 제공한다.
public class MemberContactController {
    private final MemberContactService contacts;

    @PutMapping
    // 현재 인증 회원의 연락처 설정 전체를 검증·저장한 결과를 반환한다.
    public ApiResponse<ContactStatusResponse> update(@AuthenticationPrincipal AuthenticatedMember member,
                                                     @Valid @RequestBody ContactRequest request) {
        return ApiResponse.success(contacts.update(member.memberId(), request));
    }

    @GetMapping
    // 현재 인증 회원의 주소 존재·검증·동의 상태만 반환한다.
    public ApiResponse<ContactStatusResponse> get(@AuthenticationPrincipal AuthenticatedMember member) {
        return ApiResponse.success(contacts.get(member.memberId()));
    }
}
