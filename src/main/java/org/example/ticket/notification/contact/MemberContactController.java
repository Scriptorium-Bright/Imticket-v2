package org.example.ticket.notification.contact;

import jakarta.persistence.EntityManager;
import jakarta.persistence.LockModeType;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import lombok.RequiredArgsConstructor;
import org.example.ticket.common.exception.BusinessException;
import org.example.ticket.common.response.ApiResponse;
import org.example.ticket.member.domain.Member;
import org.example.ticket.security.AuthenticatedMember;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/notifications/contact")
@RequiredArgsConstructor
// 역할: 인증 회원 본인의 Email·SMS 연락처와 동의 설정 API를 제공한다.
class MemberContactController {
    private final MemberContactService contacts;

    @PutMapping
    // 현재 인증 회원의 연락처 설정 전체를 검증·저장한 결과를 반환한다.
    ApiResponse<ContactStatus> update(@AuthenticationPrincipal AuthenticatedMember member,
                                      @Valid @RequestBody ContactRequest request) {
        return ApiResponse.success(contacts.update(member.memberId(), request));
    }

    @GetMapping
    // 현재 인증 회원의 주소 존재·검증·동의 상태만 반환한다.
    ApiResponse<ContactStatus> get(@AuthenticationPrincipal AuthenticatedMember member) {
        return ApiResponse.success(contacts.get(member.memberId()));
    }

    // 요청은 연락처와 동의를 함께 전체 교체하며, 검증 timestamp는 이 API에서 받지 않는다.
    record ContactRequest(@Email @Size(min = 1, max = 254) String email, boolean emailConsent,
                          @Pattern(regexp = "\\+[1-9][0-9]{1,14}") String phoneE164, boolean smsConsent) {}

    // 개인정보 원문을 다시 노출하지 않고 주소 등록·검증·동의 상태만 반환한다.
    record ContactStatus(boolean hasEmail, boolean emailVerified, boolean emailConsent,
                         boolean hasPhone, boolean phoneVerified, boolean smsConsent) {
        // 응답 DTO에 연락처 값 자체를 노출하지 않고 상태 정보만 복사한다.
        static ContactStatus from(MemberContact contact) {
            return new ContactStatus(contact.getEmail() != null, contact.getEmailVerifiedAt() != null,
                    contact.isEmailConsent(), contact.getPhoneE164() != null, contact.getPhoneVerifiedAt() != null,
                    contact.isSmsConsent());
        }
    }
}

@Service
@RequiredArgsConstructor
// 역할: 연락처 변경 시 소유 회원과 동의 입력을 검증하고 revision을 갱신한다.
class MemberContactService {
    private final MemberContactRepository contacts;
    private final EntityManager entityManager;

    @Transactional
    // 동의한 채널에 주소가 있는지 확인하고 회원을 잠근 뒤 revision을 저장한다.
    public MemberContactController.ContactStatus update(Long memberId, MemberContactController.ContactRequest request) {
        if (request.emailConsent() && request.email() == null || request.smsConsent() && request.phoneE164() == null) {
            throw new BusinessException(HttpStatus.BAD_REQUEST, "CONTACT_REQUIRED", "동의한 채널의 연락처를 입력해 주세요.");
        }
        if (entityManager.find(Member.class, memberId, LockModeType.PESSIMISTIC_WRITE) == null) {
            throw new BusinessException(HttpStatus.NOT_FOUND, "MEMBER_NOT_FOUND", "회원을 찾을 수 없습니다.");
        }
        var contact = contacts.findById(memberId).orElseGet(() -> new MemberContact(memberId));
        contact.update(request.email(), request.emailConsent(), request.phoneE164(), request.smsConsent());
        return MemberContactController.ContactStatus.from(contacts.save(contact));
    }

    @Transactional(readOnly = true)
    // 등록 정보가 없으면 비어 있는 상태 DTO를 만들어 반환한다.
    public MemberContactController.ContactStatus get(Long memberId) {
        return MemberContactController.ContactStatus.from(contacts.findById(memberId)
                .orElseGet(() -> new MemberContact(memberId)));
    }
}
