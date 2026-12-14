package org.example.ticket.payment.repository;

import org.example.ticket.payment.domain.PaymentAttempt;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Optional;

/** 결제 주문별 Provider 승인 시도 이력을 관리한다. */
public interface PaymentAttemptRepository extends JpaRepository<PaymentAttempt, Long> {
    /** 가장 최근 시도에 검증된 Provider transaction ID를 연결한다. */
    Optional<PaymentAttempt> findTopByPaymentOrderIdOrderByIdDesc(Long paymentOrderId);
}
