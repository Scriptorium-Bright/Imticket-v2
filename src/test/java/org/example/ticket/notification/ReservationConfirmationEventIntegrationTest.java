package org.example.ticket.notification;

import org.example.ticket.member.domain.Member;
import org.example.ticket.member.domain.MemberRole;
import org.example.ticket.member.repository.MemberRepository;
import org.example.ticket.notification.event.ReservationConfirmedEvent;
import org.example.ticket.notification.outbox.NotificationOutboxRepository;
import org.example.ticket.notification.outbox.OutboxStatus;
import org.example.ticket.payment.dto.PaymentPrepareRequest;
import org.example.ticket.payment.dto.PaymentPrepareResponse;
import org.example.ticket.payment.dto.PaymentVerifyRequest;
import org.example.ticket.payment.service.PaymentPreparationService;
import org.example.ticket.payment.service.PaymentVerificationService;
import org.example.ticket.performance.domain.Performance;
import org.example.ticket.performance.domain.PerformanceTime;
import org.example.ticket.performance.repository.PerformanceRepository;
import org.example.ticket.performance.repository.PerformanceTimeRepository;
import org.example.ticket.reservation.domain.ReservationStatus;
import org.example.ticket.reservation.dto.ReservationRequest;
import org.example.ticket.reservation.dto.ReservationResponse;
import org.example.ticket.reservation.service.ReservationBookingService;
import org.example.ticket.reservation.service.ReservationExpirationService;
import org.example.ticket.seat.domain.Seat;
import org.example.ticket.seat.domain.SeatStatus;
import org.example.ticket.seat.repository.SeatRepository;
import org.example.ticket.venue.domain.SeatGrade;
import org.example.ticket.venue.domain.VenueHall;
import org.example.ticket.venue.repository.VenueHallRepository;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.event.ApplicationEvents;
import org.springframework.test.context.event.RecordApplicationEvents;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import java.time.LocalDateTime;
import java.util.List;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;

@ActiveProfiles("test")
@SpringBootTest(properties = {
        "spring.datasource.url=jdbc:h2:mem:confirmation-outbox;MODE=MySQL;DB_CLOSE_DELAY=-1;DATABASE_TO_LOWER=TRUE",
        "notification.enabled=true",
        "notification.outbox.relay-enabled=false",
        "spring.rabbitmq.dynamic=false",
        "spring.rabbitmq.listener.simple.auto-startup=false"
})
@RecordApplicationEvents
// 역할: 새 결제 확정의 Outbox 원자성과 중복/만료 분기를 애플리케이션 통합으로 확인한다.
class ReservationConfirmationEventIntegrationTest {

    @Autowired private ApplicationEvents applicationEvents;
    @Autowired private MemberRepository memberRepository;
    @Autowired private VenueHallRepository venueHallRepository;
    @Autowired private PerformanceRepository performanceRepository;
    @Autowired private PerformanceTimeRepository performanceTimeRepository;
    @Autowired private SeatRepository seatRepository;
    @Autowired private ReservationBookingService bookingService;
    @Autowired private PaymentPreparationService paymentPreparationService;
    @Autowired private PaymentVerificationService paymentVerificationService;
    @Autowired private ReservationExpirationService expirationService;
    @Autowired private NotificationOutboxRepository outboxRepository;
    @Autowired private PlatformTransactionManager transactionManager;

    @Test
    // 새 예매 확정이 Outbox 한 행과 하나의 local event만 만들고 재검증은 중복 발행하지 않는지 확인한다.
    void 신규_예매_확정은_이벤트_한_건만_만들고_동일_결제_재검증은_추가_발행하지_않는다() {
        Fixture fixture = createFixture();
        ReservationResponse reservation = reserve(fixture);
        PaymentPrepareResponse payment = preparePayment(fixture, reservation);

        var first = paymentVerificationService.verify(
                fixture.member().getId(), payment.paymentOrderId(), new PaymentVerifyRequest(payment.providerPaymentId())
        );
        assertThat(first.reservationStatus()).isEqualTo(ReservationStatus.CONFIRMED);

        for (int i = 0; i < 10; i++) {
            paymentVerificationService.verify(
                    fixture.member().getId(), payment.paymentOrderId(), new PaymentVerifyRequest(payment.providerPaymentId())
            );
        }

        List<ReservationConfirmedEvent> events = applicationEvents.stream(ReservationConfirmedEvent.class).toList();
        assertThat(events).hasSize(1);
        assertThat(events.getFirst().reservationId()).isEqualTo(reservation.id());
        assertThat(events.getFirst().memberId()).isEqualTo(fixture.member().getId());
        assertThat(events.getFirst().eventType()).isEqualTo("RESERVATION_CONFIRMED");
        assertThat(events.getFirst().eventVersion()).isEqualTo(1);
        assertThat(outboxRepository.findByReservationId(reservation.id())).singleElement().satisfies(row -> {
            assertThat(row.getEventId()).isEqualTo(events.getFirst().eventId());
            assertThat(row.getPaymentOrderId()).isEqualTo(payment.paymentOrderId());
            assertThat(row.getStatus()).isEqualTo(OutboxStatus.PENDING);
        });
    }

    @Test
    // 만료 예약의 늦은 결제는 환불 대기와 좌석 반환 이벤트만 남기는지 확인한다.
    void 만료_예매의_결제_확인은_환불_대기만_만들고_확정_이벤트를_발행하지_않는다() {
        Fixture fixture = createFixture();
        ReservationResponse reservation = reserve(fixture);
        PaymentPrepareResponse payment = preparePayment(fixture, reservation);

        assertThat(expirationService.expire(LocalDateTime.now().plusDays(1), 10)).isEqualTo(1);
        var result = paymentVerificationService.verify(
                fixture.member().getId(), payment.paymentOrderId(), new PaymentVerifyRequest(payment.providerPaymentId())
        );

        assertThat(result.paymentStatus().name()).isEqualTo("REFUND_PENDING");
        assertThat(result.reservationStatus()).isEqualTo(ReservationStatus.EXPIRED);
        assertThat(seatRepository.findById(fixture.seat().getId()).orElseThrow().getStatus())
                .isEqualTo(SeatStatus.AVAILABLE);
        assertThat(applicationEvents.stream(ReservationConfirmedEvent.class)).isEmpty();
        assertThat(outboxRepository.findByReservationId(reservation.id())).extracting(row -> row.getEventType())
                .containsExactlyInAnyOrder("RESERVATION_EXPIRED", "SEATS_RELEASED", "REFUND_PENDING");
    }

    @Test
    // 확정 transaction rollback이 도메인 상태와 Outbox 행을 함께 되돌리는지 확인한다.
    void transactionRollbackUndoesTheConfirmationAndItsOutboxRow() {
        Fixture fixture = createFixture();
        ReservationResponse reservation = reserve(fixture);
        PaymentPrepareResponse payment = preparePayment(fixture, reservation);

        new TransactionTemplate(transactionManager).executeWithoutResult(transaction -> {
            var verification = paymentVerificationService.verify(fixture.member().getId(),
                    payment.paymentOrderId(), new PaymentVerifyRequest(payment.providerPaymentId()));
            assertThat(verification.reservationStatus()).isEqualTo(ReservationStatus.CONFIRMED);
            assertThat(outboxRepository.findByReservationId(reservation.id())).hasSize(1);
            transaction.setRollbackOnly();
        });

        assertThat(outboxRepository.findByReservationId(reservation.id())).isEmpty();
        assertThat(seatRepository.findById(fixture.seat().getId()).orElseThrow().getStatus()).isEqualTo(SeatStatus.LOCKED);
        var retried = paymentVerificationService.verify(fixture.member().getId(), payment.paymentOrderId(),
                new PaymentVerifyRequest(payment.providerPaymentId()));
        assertThat(retried.reservationStatus()).isEqualTo(ReservationStatus.CONFIRMED);
        assertThat(outboxRepository.findByReservationId(reservation.id())).hasSize(1);
    }

    // 통합 테스트용 회원·회차·좌석 상태를 만든다.
    private Fixture createFixture() {
        Member member = memberRepository.save(Member.builder()
                .username("notify-" + UUID.randomUUID())
                .passwordHash("not-used-in-service-test")
                .role(MemberRole.MEMBER)
                .build());
        VenueHall hall = venueHallRepository.save(VenueHall.builder().name("notify-hall-" + UUID.randomUUID()).build());
        Performance performance = performanceRepository.save(Performance.builder()
                .title("notify-performance-" + UUID.randomUUID())
                .build());
        PerformanceTime time = performanceTimeRepository.save(PerformanceTime.builder()
                .performance(performance)
                .venueHall(hall)
                .startsAt(LocalDateTime.now().plusDays(1))
                .build());
        Seat seat = seatRepository.save(Seat.builder()
                .performanceTime(time)
                .section("A")
                .rowNumber(1)
                .seatNumber(1)
                .grade(SeatGrade.R)
                .price(10000)
                .status(SeatStatus.AVAILABLE)
                .build());
        return new Fixture(member, time, seat);
    }

    // fixture 좌석을 예약해 결제 대기 상태를 만든다.
    private ReservationResponse reserve(Fixture fixture) {
        return bookingService.preReserve(
                fixture.member().getId(),
                "notification-reservation-" + UUID.randomUUID(),
                new ReservationRequest(fixture.performanceTime().getId(), List.of(fixture.seat().getId()))
        );
    }

    // 검증 가능한 주문·결제 시도를 생성한다.
    private PaymentPrepareResponse preparePayment(Fixture fixture, ReservationResponse reservation) {
        return paymentPreparationService.prepare(
                fixture.member().getId(),
                "notification-payment-" + UUID.randomUUID(),
                new PaymentPrepareRequest(reservation.id())
        );
    }

    // 예약 생성과 결제 검증 테스트가 공유하는 최소 도메인 그래프다.
    private record Fixture(Member member, PerformanceTime performanceTime, Seat seat) {
    }
}
