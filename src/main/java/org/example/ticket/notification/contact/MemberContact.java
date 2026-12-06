package org.example.ticket.notification.contact;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

import java.time.Instant;
import java.util.Objects;

@Entity
@Table(name = "member_contact")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class MemberContact {
    @Id
    private Long memberId;
    @Column(length = 254)
    private String email;
    @Column(length = 16)
    private String phoneE164;
    private Instant emailVerifiedAt;
    private Instant phoneVerifiedAt;
    private boolean emailConsent;
    private boolean smsConsent;
    private long emailRevision;
    private long smsRevision;

    MemberContact(Long memberId) {
        this.memberId = memberId;
    }

    void update(String email, boolean emailConsent, String phoneE164, boolean smsConsent) {
        if (!Objects.equals(this.email, email)) {
            emailVerifiedAt = null;
        }
        if (!Objects.equals(this.phoneE164, phoneE164)) {
            phoneVerifiedAt = null;
        }
        if (!Objects.equals(this.email, email) || this.emailConsent != emailConsent) {
            emailRevision++;
        }
        if (!Objects.equals(this.phoneE164, phoneE164) || this.smsConsent != smsConsent) {
            smsRevision++;
        }
        this.email = email;
        this.phoneE164 = phoneE164;
        this.emailConsent = emailConsent;
        this.smsConsent = smsConsent;
    }

    public boolean canEmail() {
        return email != null && emailVerifiedAt != null && emailConsent;
    }

    public boolean canText() {
        return phoneE164 != null && phoneVerifiedAt != null && smsConsent;
    }
}
