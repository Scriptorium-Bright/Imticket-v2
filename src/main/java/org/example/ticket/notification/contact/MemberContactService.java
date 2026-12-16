package org.example.ticket.notification.contact;

import jakarta.persistence.EntityManager;
import jakarta.persistence.LockModeType;
import lombok.RequiredArgsConstructor;
import org.example.ticket.common.exception.BusinessException;
import org.example.ticket.member.domain.Member;
import org.example.ticket.notification.contact.dto.ContactRequest;
import org.example.ticket.notification.contact.dto.ContactStatusResponse;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** 회원 소유권과 동의를 검증하고 연락처 revision을 갱신한다. */
@Service
@RequiredArgsConstructor
public class MemberContactService {
    private final MemberContactRepository contacts;
    private final EntityManager entityManager;

    @Transactional
    public ContactStatusResponse update(Long memberId, ContactRequest request) {
        if (request.emailConsent() && request.email() == null
                || request.smsConsent() && request.phoneE164() == null) {
            throw new BusinessException(HttpStatus.BAD_REQUEST, "CONTACT_REQUIRED", "동의한 채널의 연락처를 입력해 주세요.");
        }
        if (entityManager.find(Member.class, memberId, LockModeType.PESSIMISTIC_WRITE) == null) {
            throw new BusinessException(HttpStatus.NOT_FOUND, "MEMBER_NOT_FOUND", "회원을 찾을 수 없습니다.");
        }
        var contact = contacts.findById(memberId).orElseGet(() -> new MemberContact(memberId));
        contact.update(request.email(), request.emailConsent(), request.phoneE164(), request.smsConsent());
        return ContactStatusResponse.from(contacts.save(contact));
    }

    @Transactional(readOnly = true)
    public ContactStatusResponse get(Long memberId) {
        return ContactStatusResponse.from(contacts.findById(memberId)
                .orElseGet(() -> new MemberContact(memberId)));
    }
}
