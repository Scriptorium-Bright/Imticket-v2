package org.example.ticket.reservation.service;

import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import lombok.RequiredArgsConstructor;
import org.example.ticket.common.exception.BusinessException;
import org.example.ticket.member.domain.Member;
import org.example.ticket.reservation.domain.*;
import org.example.ticket.reservation.dto.*;
import org.example.ticket.reservation.repository.*;
import org.example.ticket.seat.domain.*;
import org.example.ticket.seat.repository.SeatRepository;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.List;
import java.util.UUID;
import java.util.function.Supplier;

/** 좌석 행 잠금부터 예약·ReservedSeat 저장까지를 하나의 원자적 예매 transaction으로 수행한다. */
@Service
@RequiredArgsConstructor
public class ReservationCreationService {
    private final ReservationIdempotencyRepository idempotencyRepository;
    private final ReservationRepository reservationRepository;
    private final ReservedSeatBulkRepository reservedSeatBulkRepository;
    private final SeatRepository seatRepository;
    private final MeterRegistry meterRegistry;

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
        recordTransactionDuration();

        ReservationIdempotency claim = measurePhase("idempotency_lock", () ->
                idempotencyRepository.findByIdForUpdate(claimId)
                        .orElseThrow(() -> conflict("IDEMPOTENCY_PROCESSING", "예약 요청 소유권을 확인할 수 없습니다.")));
        if (!claim.ownedBy(memberId, requestHash, attemptToken)) {
            throw conflict("IDEMPOTENCY_PROCESSING", "다른 요청이 같은 멱등 키를 처리 중입니다.");
        }

        List<Long> seatIds = request.seatIds().stream().distinct().sorted().toList();
        if (seatIds.size() != request.seatIds().size()) {
            throw badRequest("DUPLICATED_SEAT", "중복 좌석이 포함되어 있습니다.");
        }

        List<Seat> seats = measurePhase("seat_lock_query", () ->
                seatRepository.findByPerformanceTimeIdAndIdsForUpdate(request.performanceTimeId(), seatIds));
        recordDurationAfterTransaction("reservation.creation.seat_lock_hold", "outcome");
        if (seats.size() != seatIds.size()) {
            throw badRequest("SEAT_NOT_FOUND", "공연 회차에 속하지 않는 좌석이 포함되어 있습니다.");
        }
        if (seats.stream().anyMatch(seat -> seat.getStatus() != SeatStatus.AVAILABLE)) {
            throw conflict("SEAT_UNAVAILABLE", "이미 선점되거나 판매된 좌석이 있습니다.");
        }

        // The locked claim has a non-null FK to Member, so reuse its lazy reference instead of selecting Member again.
        Member member = measurePhase("member_reference", claim::getMember);

        if (bulkSeatStatus) {
            int updatedSeats = measurePhase("seat_status_update", () ->
                    seatRepository.lockAvailableSeats(request.performanceTimeId(), seatIds));
            if (updatedSeats != seatIds.size()) {
                throw conflict("SEAT_UNAVAILABLE", "이미 선점되거나 판매된 좌석이 있습니다.");
            }
        } else {
            measurePhase("seat_status_update", () -> {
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
            measurePhase("reservation_save_call", () -> {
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
            measurePhase("reservation_save_call", () -> reservationRepository.save(reservation));
        }
        claim.succeed(reservation);
        return ReservationResponse.from(reservation);
    }

    /** Spring transaction 완료 시점까지 전체 생성 시간을 측정하도록 등록한다. */
    private void recordTransactionDuration() {
        recordDurationAfterTransaction("reservation.creation.transaction", "outcome");
    }

    /** 완료 결과를 태그로 남기며 transaction synchronization이 없으면 즉시 측정한다. */
    private void recordDurationAfterTransaction(String metricName, String outcomeTag) {
        Timer.Sample sample = Timer.start(meterRegistry);
        if (!TransactionSynchronizationManager.isSynchronizationActive()) {
            sample.stop(meterRegistry.timer(metricName, outcomeTag, "unknown"));
            return;
        }

        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
            /** commit/rollback 결과를 timer tag에 반영하고 측정을 종료한다. */
            @Override
            public void afterCompletion(int status) {
                String outcome = switch (status) {
                    case STATUS_COMMITTED -> "committed";
                    case STATUS_ROLLED_BACK -> "rolled_back";
                    default -> "unknown";
                };
                sample.stop(meterRegistry.timer(metricName, outcomeTag, outcome));
            }
        });
    }

    /** 예약 생성의 한 DB 처리 구간을 phase별 timer로 계측한다. */
    private <T> T measurePhase(String phase, Supplier<T> operation) {
        return meterRegistry.timer("reservation.creation.phase", "phase", phase).record(operation);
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
