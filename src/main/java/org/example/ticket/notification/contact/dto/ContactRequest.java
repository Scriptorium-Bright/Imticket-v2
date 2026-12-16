package org.example.ticket.notification.contact.dto;

import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/** 연락처와 채널 동의를 한 번에 교체하는 요청이다. 검증 시각은 받지 않는다. */
public record ContactRequest(@Email @Size(min = 1, max = 254) String email, boolean emailConsent,
                             @Pattern(regexp = "\\+[1-9][0-9]{1,14}") String phoneE164, boolean smsConsent) {
}
