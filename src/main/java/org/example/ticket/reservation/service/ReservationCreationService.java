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

@Service
@RequiredArgsConstructor
public class ReservationCreationService {
    private final ReservationIdempotencyRepository idempotencyRepository;
    private final ReservationRepository reservationRepository;
    private final ReservedSeatBulkRepository reservedSeatBulkRepository;
    private final SeatRepository seatRepository;
    private final MeterRegistry meterRegistry;

    @Value("${reservation.optimization.bulk-seat-status:false}")
    private boolean bulkSeatStatus;

    @Value("${reservation.optimization.bulk-reserved-seats:false}")
    private boolean bulkReservedSeats;

    @Value("${reservation.hold-duration}")
    private Duration holdDuration;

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

    private void recordTransactionDuration() {
        recordDurationAfterTransaction("reservation.creation.transaction", "outcome");
    }

    private void recordDurationAfterTransaction(String metricName, String outcomeTag) {
        Timer.Sample sample = Timer.start(meterRegistry);
        if (!TransactionSynchronizationManager.isSynchronizationActive()) {
            sample.stop(meterRegistry.timer(metricName, outcomeTag, "unknown"));
            return;
        }

        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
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

    private <T> T measurePhase(String phase, Supplier<T> operation) {
        return meterRegistry.timer("reservation.creation.phase", "phase", phase).record(operation);
    }

    private BusinessException conflict(String code, String message) {
        return new BusinessException(HttpStatus.CONFLICT, code, message);
    }
    private BusinessException badRequest(String code, String message) {
        return new BusinessException(HttpStatus.BAD_REQUEST, code, message);
    }
}
