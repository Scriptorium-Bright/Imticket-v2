package org.example.ticket.payment.service;

import org.example.ticket.notification.constant.InAppNotificationType;

import org.example.ticket.reservation.constant.ReservationStatus;
import org.example.ticket.payment.constant.PaymentOrderStatus;

import lombok.RequiredArgsConstructor;
import org.example.ticket.common.exception.BusinessException;
import org.example.ticket.payment.domain.*;
import org.example.ticket.payment.dto.*;
import org.example.ticket.payment.repository.*;
import org.example.ticket.notification.event.ReservationConfirmedEvent;
import org.example.ticket.notification.event.InAppEvent;
import org.example.ticket.notification.outbox.OutboxWriter;
import org.example.ticket.reservation.domain.*;
import org.example.ticket.reservation.repository.*;
import org.example.ticket.reservation.service.ReservationExpiryTransition;
import org.example.ticket.seat.cache.SeatMapCache;
import org.example.ticket.seat.cache.SeatWriteBack;
import org.example.ticket.seat.domain.Seat;
import org.example.ticket.seat.constant.SeatStatus;
import org.example.ticket.seat.repository.SeatRepository;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.time.Instant;
import java.util.List;

/** 검증된 결제를 예약·좌석 상태로 반영하고 확정/환불 알림 의도를 기록한다. */
@Service
@RequiredArgsConstructor
public class PaymentCompletionService {
    private final PaymentOrderRepository orderRepository;
    private final PaymentAttemptRepository attemptRepository;
    private final ReservationRepository reservationRepository;
    private final ReservedSeatRepository reservedSeatRepository;
    private final SeatRepository seatRepository;
    private final SeatMapCache seatMapCache;
    private final SeatWriteBack writeBack;
    private final OutboxWriter outboxWriter;
    private final ReservationExpiryTransition expiryTransition;

    /** 소유권·결제 내용·락 상태를 확인하고 상태 변경과 알림 Outbox를 한 DB transaction에 반영한다. */
    @Transactional
    public PaymentVerificationResponse complete(Long memberId, Long paymentOrderId, VerifiedPayment verified) {
        Long reservationId = orderRepository.findReservationIdById(paymentOrderId)
                .orElseThrow(() -> notFound("PAYMENT_ORDER_NOT_FOUND", "결제 주문을 찾을 수 없습니다."));
        Reservation reservation = reservationRepository.findByIdForUpdate(reservationId)
                .orElseThrow(() -> notFound("RESERVATION_NOT_FOUND", "예약을 찾을 수 없습니다."));
        List<Long> seatIds = reservedSeatRepository.findSeatIdsByReservationIds(List.of(reservationId));
        List<Seat> seats = seatIds.isEmpty() ? List.of() : seatRepository.findByIdsForUpdate(seatIds);
        PaymentOrder order = orderRepository.findByIdForUpdate(paymentOrderId)
                .orElseThrow(() -> notFound("PAYMENT_ORDER_NOT_FOUND", "결제 주문을 찾을 수 없습니다."));

        if (!order.getMember().getId().equals(memberId)) {
            throw new BusinessException(HttpStatus.FORBIDDEN, "PAYMENT_NOT_OWNER", "본인의 결제만 확인할 수 있습니다.");
        }
        if (order.getStatus() == PaymentOrderStatus.APPLIED
                || order.getStatus() == PaymentOrderStatus.REFUND_PENDING
                || order.getStatus() == PaymentOrderStatus.REFUNDED) {
            return PaymentVerificationResponse.of(order, reservation, verified.providerTransactionId());
        }
        validate(order, verified);

        PaymentAttempt attempt = attemptRepository.findTopByPaymentOrderIdOrderByIdDesc(order.getId())
                .orElseThrow(() -> notFound("PAYMENT_ATTEMPT_NOT_FOUND", "결제 시도를 찾을 수 없습니다."));
        attempt.verify(verified.providerTransactionId(), verified.approvedAt());
        order.markPaidUnapplied();

        boolean expired = reservation.getStatus() == ReservationStatus.EXPIRED
                || (reservation.getStatus() == ReservationStatus.PENDING_PAYMENT
                    && reservation.getExpiredAt() != null
                    && reservation.getExpiredAt().isBefore(LocalDateTime.now()));

        if (expired) {
            if (reservation.getStatus() == ReservationStatus.PENDING_PAYMENT) {
                expiryTransition.expire(reservation, seats);
            }
            order.requestRefund();
            outboxWriter.enqueue(InAppEvent.reservation(InAppNotificationType.REFUND_PENDING, memberId,
                    reservation.getId(), Instant.now()), order.getId());
        } else {
            if (writeBack.enabled() && (reservation.getStatus() != ReservationStatus.PENDING_PAYMENT
                    || seats.isEmpty() || seats.size() != seatIds.size() || writeBack.heldSeats(seats).size() != seats.size())) {
                throw new BusinessException(HttpStatus.CONFLICT, "SEAT_HOLD_UNVERIFIED", "결제에 연결된 좌석 권한을 확인할 수 없습니다.");
            }
            reservation.confirm();
            if (!writeBack.enabled()) {
                seats.forEach(Seat::reserve);
            }
            if (!seats.isEmpty()) {
                Long timeId = seats.getFirst().getPerformanceTime().getId();
                writeBack.enqueue(timeId, seats, SeatStatus.RESERVED);
                seatMapCache.seatsChangedAfterCommit(timeId, seats, false);
            }
            order.apply();
            var event = ReservationConfirmedEvent.create(reservation.getId(), reservation.getMember().getId());
            outboxWriter.enqueue(event, order.getId());
        }
        return PaymentVerificationResponse.of(order, reservation, verified.providerTransactionId());
    }

    // merchant order ID, 승인 금액, 통화가 주문과 같은지 검사한다.
    private void validate(PaymentOrder order, VerifiedPayment verified) {
        if (!order.getMerchantOrderId().equals(verified.merchantOrderId())
                || !order.getAmount().equals(verified.amount())
                || !order.getCurrency().equals(verified.currency())) {
            throw new BusinessException(HttpStatus.CONFLICT, "PAYMENT_DETAILS_MISMATCH", "결제 승인 정보가 주문과 일치하지 않습니다.");
        }
    }

    // 도메인 조회 실패를 공통 404 오류 계약으로 변환한다.
    private BusinessException notFound(String code, String message) {
        return new BusinessException(HttpStatus.NOT_FOUND, code, message);
    }
}
