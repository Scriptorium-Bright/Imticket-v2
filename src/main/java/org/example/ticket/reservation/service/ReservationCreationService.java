package org.example.ticket.reservation.service;

import org.example.ticket.seat.constant.SeatStatus;
import org.example.ticket.reservation.constant.ReservationStatus;

import lombok.RequiredArgsConstructor;
import org.example.ticket.common.exception.BusinessException;
import org.example.ticket.member.domain.Member;
import org.example.ticket.reservation.domain.*;
import org.example.ticket.reservation.dto.*;
import org.example.ticket.reservation.repository.*;
import org.example.ticket.reservation.metrics.ReservationMetrics;
import org.example.ticket.seat.cache.SeatMapCache;
import org.example.ticket.seat.cache.SeatWriteBack;
import org.example.ticket.seat.domain.*;
import org.example.ticket.seat.repository.SeatRepository;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.List;
import java.util.UUID;

/** 좌석 행 잠금부터 예약·ReservedSeat 저장까지를 하나의 원자적 예매 transaction으로 수행한다. */
@Service
@RequiredArgsConstructor
public class ReservationCreationService {
    private final ReservationIdempotencyRepository idempotencyRepository;
    private final ReservationRepository reservationRepository;
    private final ReservedSeatBulkRepository reservedSeatBulkRepository;
    private final SeatRepository seatRepository;
    private final SeatMapCache seatMapCache;
    private final SeatWriteBack writeBack;
    private final ReservationMetrics metrics;

    // true면 managed entity 변경 대신 조건부 native UPDATE 경로를 선택한다.
    @Value("${reservation.optimization.bulk-seat-status:false}")
    private boolean bulkSeatStatus;

    // true면 ReservedSeat 연관 cascade 대신 JDBC multi-row INSERT를 선택한다.
    @Value("${reservation.optimization.bulk-reserved-seats:false}")
    private boolean bulkReservedSeats;

    @Value("${reservation.hold-duration}")
    private Duration holdDuration;

    /** 멱등 claim과 좌석을 검증·잠근 뒤 좌석 상태 및 예약을 함께 저장한다. */
    @Transactional
    public ReservationResponse create(Long memberId, ReservationRequest request,
                                      String requestHash, Long claimId, String attemptToken) {
        metrics.recordCreationTransaction();

        ReservationIdempotency claim = metrics.measurePhase("idempotency_lock", () ->
                idempotencyRepository.findByIdForUpdate(claimId)
                        .orElseThrow(() -> conflict("IDEMPOTENCY_PROCESSING", "예약 요청 소유권을 확인할 수 없습니다.")));
        if (!claim.ownedBy(memberId, requestHash, attemptToken)) {
            throw conflict("IDEMPOTENCY_PROCESSING", "다른 요청이 같은 멱등 키를 처리 중입니다.");
        }

        List<Long> seatIds = request.seatIds().stream().distinct().sorted().toList();
        if (seatIds.size() != request.seatIds().size()) {
            throw badRequest("DUPLICATED_SEAT", "중복 좌석이 포함되어 있습니다.");
        }

        List<Seat> seats = metrics.measurePhase("seat_lock_query", () ->
                seatRepository.findByPerformanceTimeIdAndIdsForUpdate(request.performanceTimeId(), seatIds));
        metrics.recordSeatLockHold();
        if (seats.size() != seatIds.size()) {
            throw badRequest("SEAT_NOT_FOUND", "공연 회차에 속하지 않는 좌석이 포함되어 있습니다.");
        }
        if (!writeBack.allAvailable(seats)) {
            throw conflict("SEAT_UNAVAILABLE", "이미 선점되거나 판매된 좌석이 있습니다.");
        }

        // The locked claim has a non-null FK to Member, so reuse its lazy reference instead of selecting Member again.
        Member member = metrics.measurePhase("member_reference", claim::getMember);

        if (writeBack.enabled()) {
            metrics.measurePhase("seat_status_update", () -> {
                writeBack.enqueue(request.performanceTimeId(), seats, SeatStatus.LOCKED);
                return null;
            });
        } else if (bulkSeatStatus) {
            int updatedSeats = metrics.measurePhase("seat_status_update", () ->
                    seatRepository.lockAvailableSeats(request.performanceTimeId(), seatIds));
            if (updatedSeats != seatIds.size()) {
                throw conflict("SEAT_UNAVAILABLE", "이미 선점되거나 판매된 좌석이 있습니다.");
            }
        } else {
            metrics.measurePhase("seat_status_update", () -> {
                seats.forEach(Seat::lock);
                return null;
            });
        }

        Reservation reservation = Reservation.builder()
                .reservationCode(UUID.randomUUID().toString())
                .member(member)
                .totalPrice(seats.stream().mapToInt(Seat::getPrice).sum())
                .status(ReservationStatus.PENDING_PAYMENT)
                .expiredAt(LocalDateTime.now().plus(holdDuration))
                .build();
        if (bulkReservedSeats) {
            metrics.measurePhase("reservation_save_call", () -> {
                reservationRepository.save(reservation);
                int insertedSeats = reservedSeatBulkRepository.insertAll(reservation.getId(), seatIds);
                if (insertedSeats != seatIds.size()) {
                    throw new IllegalStateException("Reserved seat insert count differs from selected seats");
                }
                return reservation;
            });
        } else {
            reservation.setReservedSeats(seats.stream()
                    .map(seat -> ReservedSeat.builder().reservation(reservation).seat(seat).build())
                    .toList());
            metrics.measurePhase("reservation_save_call", () -> reservationRepository.save(reservation));
        }
        claim.succeed(reservation);
        seatMapCache.seatsChangedAfterCommit(request.performanceTimeId(), seats, bulkSeatStatus);
        return ReservationResponse.from(reservation);
    }

    /** 좌석 경합·멱등 소유권 충돌을 공통 409 도메인 오류로 만든다. */
    private BusinessException conflict(String code, String message) {
        return new BusinessException(HttpStatus.CONFLICT, code, message);
    }
    /** 요청 값·좌석 식별 오류를 공통 400 도메인 오류로 만든다. */
    private BusinessException badRequest(String code, String message) {
        return new BusinessException(HttpStatus.BAD_REQUEST, code, message);
    }
}
