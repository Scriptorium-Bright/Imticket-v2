package org.example.ticket.reservation.service;

import org.example.ticket.reservation.constant.IdempotencyStatus;

import lombok.RequiredArgsConstructor;
import org.example.ticket.member.domain.Member;
import org.example.ticket.member.repository.MemberRepository;
import org.example.ticket.reservation.domain.*;
import org.example.ticket.reservation.repository.ReservationIdempotencyRepository;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.Optional;

/** 예매 멱등 claim의 독립 transaction, lease 회수와 상태 전이를 담당한다. */
@Service
@RequiredArgsConstructor
public class ReservationIdempotencyService {
    private final ReservationIdempotencyRepository repository;
    private final MemberRepository memberRepository;

    /** 예약 생성 transaction과 분리해 요청 claim을 먼저 영속화한다. */
    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public ReservationIdempotency createClaim(Long memberId, String key, String hash,
                                               String attemptToken, LocalDateTime leaseUntil) {
        Member member = memberRepository.getReferenceById(memberId);
        return repository.saveAndFlush(ReservationIdempotency.builder()
                .member(member).idempotencyKey(key).requestHash(hash)
                .status(IdempotencyStatus.PROCESSING).attemptToken(attemptToken)
                .leaseExpiresAt(leaseUntil).build());
    }

    /** 회원과 멱등 키 조합으로 이미 처리된 claim을 조회한다. */
    @Transactional(propagation = Propagation.REQUIRES_NEW, readOnly = true)
    public Optional<ReservationIdempotency> find(Long memberId, String key) {
        return repository.findByMemberIdAndIdempotencyKey(memberId, key);
    }

    /** 만료된 PROCESSING claim을 잠근 뒤 hash와 상태를 재검증하고 새 lease token을 발급한다. */
    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public boolean reclaim(Long id, String hash, String token, LocalDateTime now, LocalDateTime leaseUntil) {
        ReservationIdempotency claim = repository.findByIdForUpdate(id).orElse(null);
        if (claim == null || !claim.getRequestHash().equals(hash)) return false;
        if (claim.getStatus() == IdempotencyStatus.SUCCEEDED || claim.getStatus() == IdempotencyStatus.FAILED) return false;
        if (claim.getLeaseExpiresAt().isAfter(now)) return false;
        claim.reclaim(token, leaseUntil);
        return true;
    }

    /** 같은 token이 여전히 claim을 소유할 때만 실패 상태를 저장한다. */
    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public void failIfOwned(Long id, String token, String errorCode) {
        ReservationIdempotency claim = repository.findByIdForUpdate(id).orElse(null);
        if (claim != null && claim.getStatus() == IdempotencyStatus.PROCESSING
                && claim.getAttemptToken().equals(token)) {
            claim.fail(errorCode);
        }
    }
}
