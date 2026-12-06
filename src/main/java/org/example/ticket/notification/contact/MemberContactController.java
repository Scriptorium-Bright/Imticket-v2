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
class MemberContactController {
    private final MemberContactService contacts;

    @PutMapping
    ApiResponse<ContactStatus> update(@AuthenticationPrincipal AuthenticatedMember member,
                                      @Valid @RequestBody ContactRequest request) {
        return ApiResponse.success(contacts.update(member.memberId(), request));
    }

    @GetMapping
    ApiResponse<ContactStatus> get(@AuthenticationPrincipal AuthenticatedMember member) {
        return ApiResponse.success(contacts.get(member.memberId()));
    }

    record ContactRequest(@Email @Size(min = 1, max = 254) String email, boolean emailConsent,
                          @Pattern(regexp = "\\+[1-9][0-9]{1,14}") String phoneE164, boolean smsConsent) {}

    record ContactStatus(boolean hasEmail, boolean emailVerified, boolean emailConsent,
                         boolean hasPhone, boolean phoneVerified, boolean smsConsent) {
        static ContactStatus from(MemberContact contact) {
            return new ContactStatus(contact.getEmail() != null, contact.getEmailVerifiedAt() != null,
                    contact.isEmailConsent(), contact.getPhoneE164() != null, contact.getPhoneVerifiedAt() != null,
                    contact.isSmsConsent());
        }
    }
}

@Service
@RequiredArgsConstructor
class MemberContactService {
    private final MemberContactRepository contacts;
    private final EntityManager entityManager;

    @Transactional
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
    public MemberContactController.ContactStatus get(Long memberId) {
        return MemberContactController.ContactStatus.from(contacts.findById(memberId)
                .orElseGet(() -> new MemberContact(memberId)));
    }
}
