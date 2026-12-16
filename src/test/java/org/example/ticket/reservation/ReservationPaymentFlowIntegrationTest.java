package org.example.ticket.reservation;

import org.example.ticket.testsupport.ReservationFixture;

import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import org.example.ticket.common.exception.BusinessException;
import org.example.ticket.member.domain.Member;
import org.example.ticket.member.constant.MemberRole;
import org.example.ticket.member.repository.MemberRepository;
import org.example.ticket.payment.constant.PaymentOrderStatus;
import org.example.ticket.payment.dto.*;
import org.example.ticket.payment.service.PaymentPreparationService;
import org.example.ticket.payment.service.PaymentVerificationService;
import org.example.ticket.performance.domain.Performance;
import org.example.ticket.performance.domain.PerformanceTime;
import org.example.ticket.performance.repository.PerformanceRepository;
import org.example.ticket.performance.repository.PerformanceTimeRepository;
import org.example.ticket.reservation.constant.ReservationStatus;
import org.example.ticket.reservation.dto.ReservationDetailResponse;
import org.example.ticket.reservation.dto.ReservationRequest;
import org.example.ticket.reservation.dto.ReservationResponse;
import org.example.ticket.reservation.repository.ReservationRepository;
import org.example.ticket.reservation.service.ReservationBookingService;
import org.example.ticket.reservation.service.ReservationQueryService;
import org.example.ticket.seat.domain.Seat;
import org.example.ticket.seat.constant.SeatStatus;
import org.example.ticket.seat.dto.SeatSelectionRequest;
import org.example.ticket.seat.dto.SeatSelectionSummaryResponse;
import org.example.ticket.seat.repository.SeatRepository;
import org.example.ticket.seat.service.SeatSelectionService;
import org.example.ticket.venue.constant.SeatGrade;
import org.example.ticket.venue.domain.VenueHall;
import org.example.ticket.venue.repository.VenueHallRepository;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;

import java.time.LocalDateTime;
import java.util.List;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

@ActiveProfiles("test")
@SpringBootTest
class ReservationPaymentFlowIntegrationTest {

    @Autowired private MemberRepository memberRepository;
    @Autowired private VenueHallRepository venueHallRepository;
    @Autowired private PerformanceRepository performanceRepository;
    @Autowired private PerformanceTimeRepository performanceTimeRepository;
    @Autowired private SeatRepository seatRepository;
    @Autowired private ReservationRepository reservationRepository;
    @Autowired private MeterRegistry meterRegistry;
    @Autowired private SeatSelectionService seatSelectionService;
    @Autowired private ReservationBookingService bookingService;
    @Autowired private ReservationQueryService reservationQueryService;
    @Autowired private PaymentPreparationService paymentPreparationService;
    @Autowired private PaymentVerificationService paymentVerificationService;

    @Test
    void 선택한_좌석의_정보와_총액을_확인할_수_있다() {
        ReservationFixture fixture = createFixture();
        Seat secondSeat = createSecondSeat(fixture);

        SeatSelectionSummaryResponse summary = seatSelectionService.summarize(
                new SeatSelectionRequest(
                        fixture.performanceTime().getId(),
                        List.of(secondSeat.getId(), fixture.seat().getId())
                )
        );

        assertThat(summary.performanceTimeId()).isEqualTo(fixture.performanceTime().getId());
        assertThat(summary.seats()).hasSize(2);
        assertThat(summary.seats().get(0).id()).isEqualTo(fixture.seat().getId());
        assertThat(summary.seats().get(1).id()).isEqualTo(secondSeat.getId());
        assertThat(summary.totalPrice()).isEqualTo(20000);
        assertThat(summary.seats()).allMatch(seat -> seat.status() == SeatStatus.AVAILABLE);
    }

    @Test
    void 동일_멱등키는_같은_예약을_반환하고_다른_사용자는_선점된_좌석을_예약할_수_없다() {
        ReservationFixture fixture = createFixture();
        Member other = createMember();

        ReservationRequest request = new ReservationRequest(
                fixture.performanceTime().getId(),
                List.of(fixture.seat().getId())
        );

        ReservationResponse first = bookingService.preReserve(
                fixture.member().getId(),
                "reservation-" + UUID.randomUUID(),
                request
        );
        String replayKey = "same-key-" + UUID.randomUUID();
        Seat secondSeat = createSecondSeat(fixture);
        ReservationRequest secondRequest = new ReservationRequest(
                fixture.performanceTime().getId(),
                List.of(secondSeat.getId())
        );
        ReservationResponse sameKeyFirst = bookingService.preReserve(
                fixture.member().getId(),
                replayKey,
                secondRequest
        );
        ReservationResponse sameKeyReplay = bookingService.preReserve(
                fixture.member().getId(),
                replayKey,
                secondRequest
        );

        assertThat(first.status()).isEqualTo(ReservationStatus.PENDING_PAYMENT);
        assertThat(sameKeyReplay.id()).isEqualTo(sameKeyFirst.id());

        assertThatThrownBy(() -> bookingService.preReserve(
                other.getId(),
                "other-" + UUID.randomUUID(),
                request
        ))
                .isInstanceOf(BusinessException.class)
                .extracting("code")
                .isEqualTo("SEAT_UNAVAILABLE");
    }

    @Test
    void 좌석을_선점하면_좌석_상태와_버전이_함께_증가한다() {
        ReservationFixture fixture = createFixture();
        Timer transactionTimer = meterRegistry.find("reservation.creation.transaction")
                .tag("outcome", "committed").timer();
        long committedTransactionsBefore = transactionTimer == null ? 0 : transactionTimer.count();
        Timer seatLockTimer = meterRegistry.find("reservation.creation.phase")
                .tag("phase", "seat_lock_query").timer();
        long seatLockCallsBefore = seatLockTimer == null ? 0 : seatLockTimer.count();
        Timer seatLockHoldTimer = meterRegistry.find("reservation.creation.seat_lock_hold")
                .tag("outcome", "committed").timer();
        long seatLockHoldCallsBefore = seatLockHoldTimer == null ? 0 : seatLockHoldTimer.count();
        Timer memberReferenceTimer = meterRegistry.find("reservation.creation.phase")
                .tag("phase", "member_reference").timer();
        long memberReferenceCallsBefore = memberReferenceTimer == null ? 0 : memberReferenceTimer.count();

        bookingService.preReserve(
                fixture.member().getId(),
                "reservation-lock-" + UUID.randomUUID(),
                new ReservationRequest(fixture.performanceTime().getId(), List.of(fixture.seat().getId()))
        );

        Seat lockedSeat = seatRepository.findById(fixture.seat().getId()).orElseThrow();
        assertThat(lockedSeat.getStatus()).isEqualTo(SeatStatus.LOCKED);
        assertThat(lockedSeat.getVersion()).isEqualTo(1L);
        assertThat(meterRegistry.find("reservation.creation.transaction")
                .tag("outcome", "committed").timer().count()).isEqualTo(committedTransactionsBefore + 1);
        assertThat(meterRegistry.find("reservation.creation.phase")
                .tag("phase", "seat_lock_query").timer().count()).isEqualTo(seatLockCallsBefore + 1);
        assertThat(meterRegistry.find("reservation.creation.seat_lock_hold")
                .tag("outcome", "committed").timer().count()).isEqualTo(seatLockHoldCallsBefore + 1);
        assertThat(meterRegistry.find("reservation.creation.phase")
                .tag("phase", "member_reference").timer().count()).isEqualTo(memberReferenceCallsBefore + 1);
    }

    @Test
    void 여러_좌석을_선점하면_모든_좌석이_예약에_연결된다() {
        ReservationFixture fixture = createFixture();
        Seat secondSeat = createSecondSeat(fixture);

        ReservationResponse reservation = bookingService.preReserve(
                fixture.member().getId(),
                "bulk-reserved-seats-" + UUID.randomUUID(),
                new ReservationRequest(fixture.performanceTime().getId(),
                        List.of(fixture.seat().getId(), secondSeat.getId()))
        );

        ReservationDetailResponse detail = reservationQueryService.find(
                fixture.member().getId(), reservation.id());

        assertThat(detail.seats()).extracting(seat -> seat.id())
                .containsExactly(fixture.seat().getId(), secondSeat.getId());
        assertThat(seatRepository.findAllById(List.of(fixture.seat().getId(), secondSeat.getId())))
                .allMatch(seat -> seat.getStatus() == SeatStatus.LOCKED && seat.getVersion() == 1L);
    }

    @Test
    void 여러_좌석_중_하나라도_이미_선점되었으면_예약_전체를_롤백한다() {
        ReservationFixture fixture = createFixture();
        Seat availableSeat = createSecondSeat(fixture);
        bookingService.preReserve(
                fixture.member().getId(),
                "first-claim-" + UUID.randomUUID(),
                new ReservationRequest(fixture.performanceTime().getId(), List.of(fixture.seat().getId()))
        );
        long reservationsBeforeConflict = reservationRepository.count();

        assertThatThrownBy(() -> bookingService.preReserve(
                createMember().getId(),
                "partial-claim-" + UUID.randomUUID(),
                new ReservationRequest(fixture.performanceTime().getId(),
                        List.of(fixture.seat().getId(), availableSeat.getId()))
        ))
                .isInstanceOf(BusinessException.class)
                .extracting("code")
                .isEqualTo("SEAT_UNAVAILABLE");

        Seat unchangedSeat = seatRepository.findById(availableSeat.getId()).orElseThrow();
        assertThat(unchangedSeat.getStatus()).isEqualTo(SeatStatus.AVAILABLE);
        assertThat(unchangedSeat.getVersion()).isEqualTo(0L);
        assertThat(reservationRepository.count()).isEqualTo(reservationsBeforeConflict);
    }

    @Test
    void 결제_승인_검증이_완료되면_예약과_좌석이_확정되고_예약_정보를_조회할_수_있다() {
        ReservationFixture fixture = createFixture();
        ReservationResponse reservation = bookingService.preReserve(
                fixture.member().getId(),
                "reservation-" + UUID.randomUUID(),
                new ReservationRequest(fixture.performanceTime().getId(), List.of(fixture.seat().getId()))
        );

        PaymentPrepareResponse prepared = paymentPreparationService.prepare(
                fixture.member().getId(),
                "payment-" + UUID.randomUUID(),
                new PaymentPrepareRequest(reservation.id())
        );
        PaymentVerificationResponse verified = paymentVerificationService.verify(
                fixture.member().getId(),
                prepared.paymentOrderId(),
                new PaymentVerifyRequest(prepared.providerPaymentId())
        );
        ReservationDetailResponse detail = reservationQueryService.find(
                fixture.member().getId(),
                reservation.id()
        );

        assertThat(verified.paymentStatus()).isEqualTo(PaymentOrderStatus.APPLIED);
        assertThat(verified.reservationStatus()).isEqualTo(ReservationStatus.CONFIRMED);
        assertThat(detail.status()).isEqualTo(ReservationStatus.CONFIRMED);
        assertThat(detail.reservationCode()).isEqualTo(reservation.reservationCode());
        assertThat(detail.seats()).hasSize(1);
        assertThat(detail.seats().getFirst().id()).isEqualTo(fixture.seat().getId());
        assertThat(seatRepository.findById(fixture.seat().getId()).orElseThrow().getStatus())
                .isEqualTo(SeatStatus.RESERVED);
    }

    private ReservationFixture createFixture() {
        Member member = createMember();
        VenueHall hall = venueHallRepository.save(VenueHall.builder()
                .name("hall-" + UUID.randomUUID())
                .build());
        Performance performance = performanceRepository.save(Performance.builder()
                .title("performance-" + UUID.randomUUID())
                .build());
        PerformanceTime performanceTime = performanceTimeRepository.save(PerformanceTime.builder()
                .performance(performance)
                .venueHall(hall)
                .startsAt(LocalDateTime.now().plusDays(1))
                .build());
        Seat seat = seatRepository.save(Seat.builder()
                .performanceTime(performanceTime)
                .section("A")
                .rowNumber(1)
                .seatNumber(1)
                .grade(SeatGrade.R)
                .price(10000)
                .status(SeatStatus.AVAILABLE)
                .build());
        return new ReservationFixture(member, performanceTime, seat);
    }

    private Member createMember() {
        return memberRepository.save(Member.builder()
                .username("member-" + UUID.randomUUID())
                .passwordHash("not-used-in-service-test")
                .role(MemberRole.MEMBER)
                .build());
    }

    private Seat createSecondSeat(ReservationFixture fixture) {
        return createSeat(fixture, 2);
    }

    private Seat createSeat(ReservationFixture fixture, int number) {
        return seatRepository.save(Seat.builder()
                .performanceTime(fixture.performanceTime())
                .section("A")
                .rowNumber(1)
                .seatNumber(number)
                .grade(SeatGrade.R)
                .price(10000)
                .status(SeatStatus.AVAILABLE)
                .build());
    }
}
