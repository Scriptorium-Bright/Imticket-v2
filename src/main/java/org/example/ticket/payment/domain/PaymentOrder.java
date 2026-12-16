package org.example.ticket.payment.domain;

import org.example.ticket.payment.constant.PaymentOrderStatus;

import jakarta.persistence.*;
import lombok.*;
import org.example.ticket.member.domain.Member;
import org.example.ticket.reservation.domain.Reservation;

/** 예약당 결제 주문 하나의 승인 금액, 멱등 키와 반영·환불 상태를 보존한다. */
@Entity
@Table(name = "payment_order",
        uniqueConstraints = {
                @UniqueConstraint(name = "uk_payment_member_idempotency", columnNames = {"member_id", "idempotency_key"}),
                @UniqueConstraint(name = "uk_payment_merchant_order", columnNames = "merchant_order_id"),
                @UniqueConstraint(name = "uk_payment_reservation", columnNames = "reservation_id")
        })
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class PaymentOrder {
    @Id @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    @OneToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "reservation_id", nullable = false)
    private Reservation reservation;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "member_id", nullable = false)
    private Member member;
    @Column(name = "merchant_order_id", nullable = false, length = 100)
    private String merchantOrderId;
    @Column(nullable = false)
    private Integer amount;
    @Column(nullable = false, length = 3)
    private String currency;
    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 30)
    private PaymentOrderStatus status;
    @Column(name = "idempotency_key", nullable = false, length = 120)
    private String idempotencyKey;
    @Column(name = "request_hash", nullable = false, length = 64)
    private String requestHash;

    /** Provider 승인은 확인했으나 예약·좌석에는 아직 적용되지 않은 상태로 바꾼다. */
    public void markPaidUnapplied() { status = PaymentOrderStatus.PAID_UNAPPLIED; }

    /** 예약과 좌석 상태까지 반영된 결제 주문을 완료 상태로 바꾼다. */
    public void apply() { status = PaymentOrderStatus.APPLIED; }

    /** 만료 예약 결제를 외부 환불해야 하는 대기 상태로 바꾼다. */
    public void requestRefund() { status = PaymentOrderStatus.REFUND_PENDING; }

    /** Provider 환불 완료가 확인된 주문을 최종 환불 상태로 바꾼다. */
    public void refund() { status = PaymentOrderStatus.REFUNDED; }
}
