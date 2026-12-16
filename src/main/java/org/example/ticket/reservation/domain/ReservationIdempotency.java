package org.example.ticket.reservation.domain;

import org.example.ticket.reservation.constant.IdempotencyStatus;

import jakarta.persistence.*;
import lombok.*;
import org.example.ticket.member.domain.Member;

import java.time.LocalDateTime;

/** 회원·멱등 키별 요청 본문, 처리 소유 token, 재시도 lease와 최종 예약 결과를 보존한다. */
@Entity
@Table(name = "reservation_idempotency",
        uniqueConstraints = @UniqueConstraint(name = "uk_reservation_idempotency_member_key",
                columnNames = {"member_id", "idempotency_key"}))
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class ReservationIdempotency {
    @Id @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "member_id", nullable = false)
    private Member member;
    @Column(name = "idempotency_key", nullable = false, length = 120)
    private String idempotencyKey;
    @Column(name = "request_hash", nullable = false, length = 64)
    private String requestHash;
    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private IdempotencyStatus status;
    @Column(name = "attempt_token", nullable = false, length = 36)
    private String attemptToken;
    @Column(name = "lease_expires_at", nullable = false)
    private LocalDateTime leaseExpiresAt;
    @OneToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "reservation_id")
    private Reservation reservation;
    @Column(name = "last_error_code", length = 80)
    private String lastErrorCode;

    /** 요청 hash와 현재 attempt token까지 일치하는 PROCESSING claim인지 확인한다. */
    public boolean ownedBy(Long memberId, String hash, String token) {
        return status == IdempotencyStatus.PROCESSING
                && member.getId().equals(memberId)
                && requestHash.equals(hash)
                && attemptToken.equals(token);
    }

    /** 만료 claim을 새 작업자 token과 lease로 다시 열어 이전 작업자의 갱신을 차단한다. */
    public void reclaim(String token, LocalDateTime leaseUntil) {
        status = IdempotencyStatus.PROCESSING;
        attemptToken = token;
        leaseExpiresAt = leaseUntil;
        lastErrorCode = null;
    }

    /** 처리 결과 예약을 연결하고 claim을 성공 완료한다. */
    public void succeed(Reservation reservation) {
        status = IdempotencyStatus.SUCCEEDED;
        this.reservation = reservation;
        leaseExpiresAt = LocalDateTime.now();
    }

    /** 실패 코드를 저장하고 현재 claim을 완료 상태로 닫는다. */
    public void fail(String errorCode) {
        status = IdempotencyStatus.FAILED;
        lastErrorCode = errorCode;
        leaseExpiresAt = LocalDateTime.now();
    }
}
