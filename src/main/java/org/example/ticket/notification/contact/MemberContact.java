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
// 역할: 회원이 선택한 Email/SMS 연락처, 검증·동의 상태와 변경 revision을 보관한다.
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

    // 회원 ID를 키로 연락처 상태의 새 aggregate를 만든다.
    MemberContact(Long memberId) {
        this.memberId = memberId;
    }

    // 주소가 바뀌면 검증을 초기화하고 연락처·동의 변경마다 채널 revision을 증가시킨다.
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

    // Email 주소·검증·동의 조건이 모두 참인 경우에만 수신 가능하다고 판정한다.
    public boolean canEmail() {
        return email != null && emailVerifiedAt != null && emailConsent;
    }

    // 전화번호·검증·동의 조건이 모두 참인 경우에만 SMS 수신 가능하다고 판정한다.
    public boolean canText() {
        return phoneE164 != null && phoneVerifiedAt != null && smsConsent;
    }
}
