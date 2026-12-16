package org.example.ticket.payment.domain;

import org.example.ticket.payment.constant.PaymentAttemptStatus;

import jakarta.persistence.*;
import lombok.*;

import java.time.LocalDateTime;

/** 한 결제 주문에서 Provider 승인 확인 시도와 외부 거래 ID를 기록한다. */
@Entity
@Table(name = "payment_attempt",
        uniqueConstraints = @UniqueConstraint(name = "uk_payment_provider_transaction",
                columnNames = "provider_transaction_id"))
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class PaymentAttempt {
    @Id @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "payment_order_id", nullable = false)
    private PaymentOrder paymentOrder;
    @Column(nullable = false, length = 40)
    private String provider;
    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private PaymentAttemptStatus status;
    @Column(name = "provider_transaction_id", length = 120)
    private String providerTransactionId;
    @Column(name = "approved_at")
    private LocalDateTime approvedAt;

    /** Provider가 확인한 거래 ID와 승인 시각을 저장하고 시도를 검증 완료로 전이한다. */
    public void verify(String transactionId, LocalDateTime approvedAt) {
        status = PaymentAttemptStatus.VERIFIED;
        providerTransactionId = transactionId;
        this.approvedAt = approvedAt;
    }
}
