package org.example.ticket.notification;

import org.example.ticket.testsupport.ReservationFixture;

import com.fasterxml.jackson.databind.JsonNode;
import org.example.ticket.member.domain.Member;
import org.example.ticket.member.constant.MemberRole;
import org.example.ticket.member.repository.MemberRepository;
import org.example.ticket.notification.constant.NotificationDeliveryStatus;
import org.example.ticket.notification.repository.NotificationDeliveryRepository;
import org.example.ticket.payment.dto.PaymentPrepareRequest;
import org.example.ticket.payment.dto.PaymentPrepareResponse;
import org.example.ticket.payment.dto.PaymentVerifyRequest;
import org.example.ticket.payment.service.PaymentPreparationService;
import org.example.ticket.reservation.dto.ReservationRequest;
import org.example.ticket.reservation.dto.ReservationResponse;
import org.example.ticket.reservation.service.ReservationBookingService;
import org.example.ticket.security.JwtService;
import org.example.ticket.performance.domain.Performance;
import org.example.ticket.performance.domain.PerformanceTime;
import org.example.ticket.performance.repository.PerformanceRepository;
import org.example.ticket.performance.repository.PerformanceTimeRepository;
import org.example.ticket.seat.domain.Seat;
import org.example.ticket.seat.constant.SeatStatus;
import org.example.ticket.seat.repository.SeatRepository;
import org.example.ticket.venue.constant.SeatGrade;
import org.example.ticket.venue.domain.VenueHall;
import org.example.ticket.venue.repository.VenueHallRepository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.test.context.ActiveProfiles;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;

@ActiveProfiles("test")
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT, properties = {
        "notification.enabled=true",
        "notification.email.gateway=fake",
        "notification.email.fake-delay-ms=3000"
})
@EnabledIfEnvironmentVariable(named = "NOTIFICATION_E2E", matches = "true")
// 역할: 느린 Email Gateway가 결제 확인 HTTP 응답을 지연시키지 않는지 검증한다.
class ReservationHttpLatencyBrokerE2ETest {

    private static final long GATEWAY_DELAY_MS = 3000;

    @Autowired private TestRestTemplate restTemplate;
    @Autowired private MemberRepository memberRepository;
    @Autowired private VenueHallRepository venueHallRepository;
    @Autowired private PerformanceRepository performanceRepository;
    @Autowired private PerformanceTimeRepository performanceTimeRepository;
    @Autowired private SeatRepository seatRepository;
    @Autowired private ReservationBookingService bookingService;
    @Autowired private PaymentPreparationService paymentPreparationService;
    @Autowired private NotificationDeliveryRepository deliveryRepository;
    @Autowired private JwtService jwtService;
    @LocalServerPort private int port;
    @Value("${notification.email.recipient}") private String recipient;

    @Test
    // 3초 Fake Gateway 지연 중 결제 확인 응답이 발송 완료를 기다리지 않는지 측정한다.
    void payment_http_response_does_not_wait_for_three_second_email_gateway() {
        ReservationFixture fixture = createFixture();
        ReservationResponse reservation = bookingService.preReserve(
                fixture.member().getId(),
                "notification-latency-reservation-" + UUID.randomUUID(),
                new ReservationRequest(fixture.performanceTime().getId(), List.of(fixture.seat().getId()))
        );
        PaymentPrepareResponse payment = paymentPreparationService.prepare(
                fixture.member().getId(),
                "notification-latency-payment-" + UUID.randomUUID(),
                new PaymentPrepareRequest(reservation.id())
        );

        HttpHeaders headers = new HttpHeaders();
        headers.setBearerAuth(jwtService.issue(fixture.member()));
        headers.setContentType(MediaType.APPLICATION_JSON);
        HttpEntity<Map<String, String>> request = new HttpEntity<>(
                Map.of("providerPaymentId", payment.providerPaymentId()), headers);

        long startedAt = System.nanoTime();
        ResponseEntity<JsonNode> response = restTemplate.postForEntity(
                "http://localhost:" + port + "/api/payments/" + payment.paymentOrderId() + "/verify",
                request,
                JsonNode.class
        );
        long elapsedMs = Duration.ofNanos(System.nanoTime() - startedAt).toMillis();

        assertThat(response.getStatusCode().value()).isEqualTo(200);
        assertThat(response.getBody()).isNotNull();
        assertThat(response.getBody().path("success").asBoolean()).isTrue();
        assertThat(response.getBody().path("data").path("reservationStatus").asText()).isEqualTo("CONFIRMED");
        assertThat(elapsedMs).isLessThan(GATEWAY_DELAY_MS);
        System.out.printf("P0-T04 http_verify_elapsed_ms=%d gateway_delay_ms=%d%n", elapsedMs, GATEWAY_DELAY_MS);

        await().atMost(Duration.ofSeconds(15)).untilAsserted(() -> {
            var deliveries = deliveryRepository.findAll().stream()
                    .filter(delivery -> recipient.equals(delivery.getRecipientId()))
                    .toList();
            assertThat(deliveries).hasSize(1);
            assertThat(deliveries.getFirst().getStatus()).isEqualTo(NotificationDeliveryStatus.ACCEPTED);
        });
    }

    // HTTP 응답 분리 측정에 사용할 최소 회원·회차·좌석 데이터를 준비한다.
    private ReservationFixture createFixture() {
        Member member = memberRepository.save(Member.builder()
                .username("notification-latency-" + UUID.randomUUID())
                .passwordHash("not-used-in-service-test")
                .role(MemberRole.MEMBER)
                .build());
        VenueHall hall = venueHallRepository.save(VenueHall.builder()
                .name("notification-latency-hall-" + UUID.randomUUID())
                .build());
        Performance performance = performanceRepository.save(Performance.builder()
                .title("notification-latency-performance-" + UUID.randomUUID())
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
        return new ReservationFixture(member, time, seat);
    }
}
