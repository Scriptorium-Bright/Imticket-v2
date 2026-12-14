package org.example.ticket.payment.repository;

import jakarta.persistence.LockModeType;
import org.example.ticket.payment.domain.PaymentOrder;
import org.springframework.data.jpa.repository.*;
import org.springframework.data.repository.query.Param;

import java.util.Optional;

/** 결제 주문의 멱등 조회, 예약 연결 조회 및 상태 전이용 잠금을 제공한다. */
public interface PaymentOrderRepository extends JpaRepository<PaymentOrder, Long> {
    /** 회원과 멱등 키로 재시도 요청이 재사용할 주문을 찾는다. */
    Optional<PaymentOrder> findByMemberIdAndIdempotencyKey(Long memberId, String idempotencyKey);

    /** 결제 반영 transaction에서 주문 상태를 경쟁 없이 갱신하도록 잠근다. */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select p from PaymentOrder p where p.id = :id")
    Optional<PaymentOrder> findByIdForUpdate(@Param("id") Long id);

    /** 주문 ID만으로 연결 예약을 먼저 찾아 필요한 예약·좌석 잠금을 정한다. */
    @Query("select p.reservation.id from PaymentOrder p where p.id = :id")
    Optional<Long> findReservationIdById(@Param("id") Long id);

    /** Provider 확인 전에 소유자와 예약을 함께 읽어 추가 lazy 조회를 피한다. */
    @Query("select p from PaymentOrder p join fetch p.reservation join fetch p.member where p.id = :id")
    Optional<PaymentOrder> findByIdWithOwner(@Param("id") Long id);
}
