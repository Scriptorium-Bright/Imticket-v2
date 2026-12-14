package org.example.ticket.reservation.repository;

import jakarta.persistence.LockModeType;
import org.example.ticket.reservation.domain.ReservationIdempotency;
import org.springframework.data.jpa.repository.*;
import org.springframework.data.jpa.repository.EntityGraph;
import org.springframework.data.repository.query.Param;

import java.util.Optional;

/** 예매 idempotency claim을 키 조회하고 상태 전이 시 잠그는 저장소다. */
public interface ReservationIdempotencyRepository extends JpaRepository<ReservationIdempotency, Long> {
    /** 기존 재요청 응답을 만들 수 있도록 연결 예약을 함께 가져온다. */
    @EntityGraph(attributePaths = "reservation")
    Optional<ReservationIdempotency> findByMemberIdAndIdempotencyKey(Long memberId, String idempotencyKey);

    /** claim 소유권을 확인하거나 상태를 갱신하기 전에 해당 row를 잠근다. */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select i from ReservationIdempotency i where i.id = :id")
    Optional<ReservationIdempotency> findByIdForUpdate(@Param("id") Long id);
}
