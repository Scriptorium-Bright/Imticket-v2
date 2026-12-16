package org.example.ticket.payment.dto;
import org.example.ticket.payment.domain.PaymentOrder;
import org.example.ticket.payment.constant.PaymentOrderStatus;
import org.example.ticket.reservation.domain.Reservation;
import org.example.ticket.reservation.constant.ReservationStatus;
/** 결제 주문과 예약 상태를 함께 반환해 클라이언트가 반영 결과를 확인하도록 한다. */
public record PaymentVerificationResponse(Long paymentOrderId, PaymentOrderStatus paymentStatus,
                                          Long reservationId, ReservationStatus reservationStatus,
                                          String providerTransactionId) {
    /** 완료된 주문·예약 엔티티에서 외부 응답 필드만 추린다. */
    public static PaymentVerificationResponse of(PaymentOrder order, Reservation reservation, String transactionId) {
        return new PaymentVerificationResponse(order.getId(), order.getStatus(), reservation.getId(),
                reservation.getStatus(), transactionId);
    }
}
