package org.example.ticket.notification.contact.dto;

import org.example.ticket.notification.contact.MemberContact;

/** 개인정보 원문을 감추고 연락처 검증·동의 상태만 반환한다. */
public record ContactStatusResponse(boolean hasEmail, boolean emailVerified, boolean emailConsent,
                                    boolean hasPhone, boolean phoneVerified, boolean smsConsent) {
    public static ContactStatusResponse from(MemberContact contact) {
        return new ContactStatusResponse(contact.getEmail() != null, contact.getEmailVerifiedAt() != null,
                contact.isEmailConsent(), contact.getPhoneE164() != null, contact.getPhoneVerifiedAt() != null,
                contact.isSmsConsent());
    }
}
