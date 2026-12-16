package org.example.ticket.reservation.repository;

import jakarta.persistence.LockModeType;
import org.example.ticket.reservation.domain.Reservation;
import org.example.ticket.reservation.constant.ReservationStatus;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.*;
import org.springframework.data.repository.query.Param;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

/** 예약 조회·저장과 만료/결제 상태 전이에 필요한 비관적 잠금 질의를 제공한다. */
public interface ReservationRepository extends JpaRepository<Reservation, Long> {
    /** 결제 확정 전 예약 row를 잠가 만료 배치와 동시에 상태가 바뀌지 않게 한다. */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select r from Reservation r where r.id = :id")
    Optional<Reservation> findByIdForUpdate(@Param("id") Long id);

    /** 상태와 만료 시각으로 처리 후보 ID만 제한된 페이지 크기만큼 선별한다. */
    @Query("select r.id from Reservation r where r.status = :status and r.expiredAt < :now order by r.expiredAt")
    List<Long> findExpiredIds(@Param("status") ReservationStatus status,
                              @Param("now") LocalDateTime now,
                              Pageable pageable);

    /** 후보 예약을 ID 순으로 잠가 배치 만료 중 row lock 획득 순서를 일정하게 한다. */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select r from Reservation r where r.id in :ids order by r.id")
    List<Reservation> findByIdsForUpdate(@Param("ids") List<Long> ids);
}
