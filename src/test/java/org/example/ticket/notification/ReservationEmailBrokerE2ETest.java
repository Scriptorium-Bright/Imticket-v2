package org.example.ticket.notification;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import org.example.ticket.member.domain.Member;
import org.example.ticket.member.domain.MemberRole;
import org.example.ticket.member.repository.MemberRepository;
import org.example.ticket.notification.domain.NotificationDeliveryStatus;
import org.example.ticket.notification.event.ReservationConfirmedEvent;
import org.example.ticket.notification.outbox.NotificationOutbox;
import org.example.ticket.notification.outbox.NotificationOutboxRepository;
import org.example.ticket.notification.repository.NotificationDeliveryRepository;
import org.example.ticket.payment.dto.PaymentPrepareRequest;
import org.example.ticket.payment.dto.PaymentPrepareResponse;
import org.example.ticket.payment.dto.PaymentVerifyRequest;
import org.example.ticket.payment.service.PaymentPreparationService;
import org.example.ticket.payment.service.PaymentVerificationService;
import org.example.ticket.performance.domain.Performance;
import org.example.ticket.performance.domain.PerformanceTime;
import org.example.ticket.performance.repository.PerformanceRepository;
import org.example.ticket.performance.repository.PerformanceTimeRepository;
import org.example.ticket.reservation.dto.ReservationRequest;
import org.example.ticket.reservation.dto.ReservationResponse;
import org.example.ticket.reservation.service.ReservationBookingService;
import org.example.ticket.security.JwtService;
import org.example.ticket.seat.domain.Seat;
import org.example.ticket.seat.domain.SeatStatus;
import org.example.ticket.seat.repository.SeatRepository;
import org.example.ticket.venue.domain.SeatGrade;
import org.example.ticket.venue.domain.VenueHall;
import org.example.ticket.venue.repository.VenueHallRepository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.amqp.rabbit.connection.CorrelationData;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.test.context.ActiveProfiles;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import java.util.stream.Collectors;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;

@ActiveProfiles("test")
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT, properties = {
        "notification.enabled=true",
        "notification.email.gateway=smtp"
})
@EnabledIfEnvironmentVariable(named = "NOTIFICATION_E2E", matches = "true")
// 역할: RabbitMQ와 Mailpit을 연결해 확정 이벤트 발행·수락·중복 억제를 대사한다.
class ReservationEmailBrokerE2ETest {

    private static final String SUBJECT = "예매가 확정되었습니다.";

    @Autowired private MemberRepository memberRepository;
    @Autowired private VenueHallRepository venueHallRepository;
    @Autowired private PerformanceRepository performanceRepository;
    @Autowired private PerformanceTimeRepository performanceTimeRepository;
    @Autowired private SeatRepository seatRepository;
    @Autowired private ReservationBookingService bookingService;
    @Autowired private PaymentPreparationService paymentPreparationService;
    @Autowired private PaymentVerificationService paymentVerificationService;
    @Autowired private NotificationOutboxRepository outboxRepository;
    @Autowired private NotificationDeliveryRepository deliveryRepository;
    @Autowired private ObjectMapper objectMapper;
    @Autowired private RabbitTemplate rabbitTemplate;
    @Autowired private TestRestTemplate restTemplate;
    @Autowired private JwtService jwtService;
    @Autowired private MeterRegistry meterRegistry;
    @LocalServerPort private int port;
    @Value("${notification.exchange}")
    private String exchange;

    @Value("${notification.routing-key}")
    private String routingKey;

    @Value("${notification.queue}")
    private String queue;

    @Value("${notification.email.recipient}")
    private String recipient;

    @Value("${notification.e2e.mailpit-url:http://localhost:8025}")
    private String mailpitUrl;

    private final HttpClient httpClient = HttpClient.newHttpClient();

    @Test
    // 새 확정이 broker confirm을 받고 Mailpit SMTP 수락까지 도달하는지 검증한다.
    void fresh_confirmation_is_confirmed_by_rabbitmq_and_captured_by_mailpit() throws Exception {
        Fixture fixture = createFixture();
        ReservationResponse reservation = bookingService.preReserve(
                fixture.member().getId(),
                "notification-e2e-reservation-" + UUID.randomUUID(),
                new ReservationRequest(fixture.performanceTime().getId(), List.of(fixture.seat().getId()))
        );
        PaymentPrepareResponse payment = paymentPreparationService.prepare(
                fixture.member().getId(),
                "notification-e2e-payment-" + UUID.randomUUID(),
                new PaymentPrepareRequest(reservation.id())
        );

        Set<String> previousEventIds = deliveryRepository.findAll().stream()
                .map(delivery -> delivery.getEventId())
                .collect(Collectors.toSet());
        HttpHeaders headers = new HttpHeaders();
        headers.setBearerAuth(jwtService.issue(fixture.member()));
        headers.setContentType(MediaType.APPLICATION_JSON);
        HttpEntity<Map<String, String>> request = new HttpEntity<>(
                Map.of("providerPaymentId", payment.providerPaymentId()), headers);
        ResponseEntity<JsonNode> response = restTemplate.postForEntity(
                "http://localhost:" + port + "/api/payments/" + payment.paymentOrderId() + "/verify",
                request,
                JsonNode.class
        );
        assertThat(response.getStatusCode().value()).isEqualTo(200);
        assertThat(response.getBody()).isNotNull();
        assertThat(response.getBody().path("success").asBoolean()).isTrue();
        assertThat(response.getBody().path("data").path("reservationStatus").asText()).isEqualTo("CONFIRMED");

        String eventId = await().atMost(Duration.ofSeconds(15)).until(() ->
                deliveryRepository.findAll().stream()
                        .filter(delivery -> recipient.equals(delivery.getRecipientId()))
                        .filter(delivery -> !previousEventIds.contains(delivery.getEventId()))
                        .map(delivery -> delivery.getEventId())
                        .findFirst()
                        .orElse(null),
                id -> id != null
        );
        await().atMost(Duration.ofSeconds(15)).untilAsserted(() -> {
            var delivery = deliveryRepository.findByEventIdAndChannelAndRecipientId(
                    eventId, "EMAIL", recipient
            ).orElseThrow();
            assertThat(delivery.getStatus()).isEqualTo(NotificationDeliveryStatus.ACCEPTED);
        });

        JsonNode mailList = getMailpitJson("/api/v1/messages?limit=1000");
        JsonNode matchingFullMessage = null;
        for (JsonNode message : mailList.path("messages")) {
            if (message.toString().contains(recipient) && message.path("Subject").asText().equals(SUBJECT)) {
                String candidateId = message.path("ID").asText(message.path("id").asText());
                if (!candidateId.isBlank()) {
                    JsonNode candidate = getMailpitJson("/api/v1/message/" + candidateId);
                    if (candidate.path("Text").asText().contains(reservation.reservationCode())) {
                        matchingFullMessage = candidate;
                        break;
                    }
                }
            }
        }
        assertThat(matchingFullMessage).isNotNull();
        assertThat(matchingFullMessage.path("To").toString()).contains(recipient);
        assertThat(matchingFullMessage.path("Subject").asText()).isEqualTo(SUBJECT);
        assertThat(matchingFullMessage.path("Text").asText()).contains(reservation.reservationCode());
    }

    @Test
    // 라우팅되지 않은 메시지에서 publisher ACK와 Return을 별도 결과로 확인한다.
    void unroutable_publish_is_returned_separately_from_broker_confirm() throws Exception {
        String eventId = "unroutable-" + UUID.randomUUID();
        ReservationConfirmedEvent event = new ReservationConfirmedEvent(
                eventId, "RESERVATION_CONFIRMED", 1, -1L, -1L, java.time.Instant.now());
        CorrelationData correlation = new CorrelationData(eventId);

        rabbitTemplate.convertAndSend(exchange, "reservation.unbound." + UUID.randomUUID(), event, message -> {
            message.getMessageProperties().setHeader("eventId", eventId);
            return message;
        }, correlation);

        CorrelationData.Confirm confirm = correlation.getFuture().get(10, java.util.concurrent.TimeUnit.SECONDS);
        assertThat(confirm.isAck()).isTrue();
        assertThat(correlation.getReturned()).isNotNull();
        assertThat(correlation.getReturned().getReplyCode()).isEqualTo(312);
    }

    @Test
    // 100개 event의 발행/수락 집합을 대사하고 동일 event 재전달의 중복 발송을 막는지 확인한다.
    void one_hundred_confirmations_reconcile_and_replayed_events_do_not_send_again() throws Exception {
        int expected = 100;
        BatchFixture fixture = createBatchFixture(expected);
        List<ReservationResponse> reservations = new ArrayList<>(expected);
        for (Seat seat : fixture.seats()) {
            ReservationResponse reservation = bookingService.preReserve(
                    fixture.member().getId(),
                    "notification-batch-reservation-" + UUID.randomUUID(),
                    new ReservationRequest(fixture.performanceTime().getId(), List.of(seat.getId()))
            );
            PaymentPrepareResponse payment = paymentPreparationService.prepare(
                    fixture.member().getId(),
                    "notification-batch-payment-" + UUID.randomUUID(),
                    new PaymentPrepareRequest(reservation.id())
            );
            var result = paymentVerificationService.verify(
                    fixture.member().getId(), payment.paymentOrderId(),
                    new PaymentVerifyRequest(payment.providerPaymentId())
            );
            assertThat(result.reservationStatus().name()).isEqualTo("CONFIRMED");
            reservations.add(reservation);
        }

        Set<Long> reservationIds = reservations.stream()
                .map(ReservationResponse::id)
                .collect(Collectors.toSet());
        List<NotificationOutbox> outboxRows = outboxRepository.findAllByReservationIdIn(reservationIds).stream()
                .filter(row -> "RESERVATION_CONFIRMED".equals(row.getEventType()))
                .toList();
        List<ReservationConfirmedEvent> events = outboxRows.stream()
                .map(ReservationEmailBrokerE2ETest::toEvent)
                .toList();
        Set<String> eventIds = events.stream()
                .map(ReservationConfirmedEvent::eventId)
                .collect(Collectors.toSet());
        assertThat(outboxRows).hasSize(expected);
        assertThat(eventIds).hasSize(expected);

        await().atMost(Duration.ofSeconds(60)).untilAsserted(() -> {
            var deliveries = deliveryRepository.findAllByEventIdInAndChannelAndRecipientId(
                    eventIds, "EMAIL", recipient
            );
            assertThat(deliveries).hasSize(expected);
            assertThat(deliveries).allMatch(delivery -> delivery.getStatus() == NotificationDeliveryStatus.ACCEPTED);
        });

        Counter duplicateCounter = meterRegistry.find("notification.email.delivery")
                .tag("outcome", "duplicate").counter();
        double duplicateBefore = duplicateCounter == null ? 0 : duplicateCounter.count();
        List<CorrelationData> replays = new ArrayList<>(expected);
        for (ReservationConfirmedEvent event : events) {
            CorrelationData replay = new CorrelationData("replay-" + UUID.randomUUID());
            replays.add(replay);
            rabbitTemplate.convertAndSend(exchange, routingKey, event, message -> {
                message.getMessageProperties().setMessageId(event.eventId());
                message.getMessageProperties().setHeader("eventId", event.eventId());
                return message;
            }, replay);
        }
        for (CorrelationData replay : replays) {
            assertThat(replay.getFuture().get(10, TimeUnit.SECONDS).isAck()).isTrue();
        }
        await().atMost(Duration.ofSeconds(30)).untilAsserted(() -> {
            Counter observedDuplicateCounter = meterRegistry.find("notification.email.delivery")
                    .tag("outcome", "duplicate").counter();
            assertThat(observedDuplicateCounter).isNotNull();
            assertThat(observedDuplicateCounter.count()).isGreaterThanOrEqualTo(duplicateBefore + expected);
        });

        var reconciled = deliveryRepository.findAllByEventIdInAndChannelAndRecipientId(eventIds, "EMAIL", recipient);
        assertThat(reconciled).hasSize(expected);
        assertThat(reconciled).allMatch(delivery -> delivery.getStatus() == NotificationDeliveryStatus.ACCEPTED);

        Set<String> reservationCodes = reservations.stream()
                .map(ReservationResponse::reservationCode)
                .collect(Collectors.toSet());
        JsonNode mailList = getMailpitJson("/api/v1/messages?limit=1000");
        Set<String> mailpitReservationCodes = new HashSet<>();
        int matchingMailMessages = 0;
        for (JsonNode message : mailList.path("messages")) {
            if (!message.path("To").toString().contains(recipient)
                    || !SUBJECT.equals(message.path("Subject").asText())) {
                continue;
            }
            String messageId = message.path("ID").asText();
            if (messageId.isBlank()) {
                continue;
            }
            String body = getMailpitJson("/api/v1/message/" + messageId).path("Text").asText();
            for (String code : reservationCodes) {
                if (body.contains(code)) {
                    matchingMailMessages++;
                    mailpitReservationCodes.add(code);
                    break;
                }
            }
        }
        assertThat(mailpitReservationCodes).containsExactlyInAnyOrderElementsOf(reservationCodes);
        assertThat(matchingMailMessages).isEqualTo(expected);
        System.out.printf("P0-100 expected=%d unique_event_ids=%d accepted_deliveries=%d mailpit_messages=%d replay_skipped=%d queue=%s%n",
                expected, eventIds.size(), reconciled.size(), matchingMailMessages, expected, queue);
    }

    private static ReservationConfirmedEvent toEvent(NotificationOutbox row) {
        return new ReservationConfirmedEvent(row.getEventId(), row.getEventType(), row.getEventVersion(),
                row.getReservationId(), row.getMemberId(), row.getOccurredAt());
    }

    // Mailpit REST API에서 받은 메시지 메타데이터와 본문을 읽는다.
    private JsonNode getMailpitJson(String path) throws Exception {
        HttpRequest request = HttpRequest.newBuilder(URI.create(mailpitUrl + path)).GET().build();
        HttpResponse<String> response = httpClient.send(request, HttpResponse.BodyHandlers.ofString());
        assertThat(response.statusCode()).isEqualTo(200);
        return objectMapper.readTree(response.body());
    }

    // 단건 broker E2E에 사용할 회원·회차·좌석 fixture를 저장한다.
    private Fixture createFixture() {
        Member member = memberRepository.save(Member.builder()
                .username("notification-e2e-" + UUID.randomUUID())
                .passwordHash("not-used-in-service-test")
                .role(MemberRole.MEMBER)
                .build());
        VenueHall hall = venueHallRepository.save(VenueHall.builder()
                .name("notification-e2e-hall-" + UUID.randomUUID())
                .build());
        Performance performance = performanceRepository.save(Performance.builder()
                .title("notification-e2e-performance-" + UUID.randomUUID())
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

    // 여러 확정 이벤트를 만들기 위한 독립 좌석과 예약 대상을 준비한다.
    private BatchFixture createBatchFixture(int seatCount) {
        Member member = memberRepository.save(Member.builder()
                .username("notification-batch-" + UUID.randomUUID())
                .passwordHash("not-used-in-service-test")
                .role(MemberRole.MEMBER)
                .build());
        VenueHall hall = venueHallRepository.save(VenueHall.builder()
                .name("notification-batch-hall-" + UUID.randomUUID())
                .build());
        Performance performance = performanceRepository.save(Performance.builder()
                .title("notification-batch-performance-" + UUID.randomUUID())
                .build());
        PerformanceTime time = performanceTimeRepository.save(PerformanceTime.builder()
                .performance(performance)
                .venueHall(hall)
                .startsAt(LocalDateTime.now().plusDays(1))
                .build());
        List<Seat> seats = new ArrayList<>(seatCount);
        for (int seatNumber = 1; seatNumber <= seatCount; seatNumber++) {
            seats.add(Seat.builder()
                    .performanceTime(time)
                    .section("A")
                    .rowNumber(1)
                    .seatNumber(seatNumber)
                    .grade(SeatGrade.R)
                    .price(10000)
                    .status(SeatStatus.AVAILABLE)
                    .build());
        }
        return new BatchFixture(member, time, seatRepository.saveAll(seats));
    }

    // 단일 확정 메일 E2E에서 예약을 만들 때 사용한다.
    private record Fixture(Member member, PerformanceTime performanceTime, Seat seat) {
    }

    // 여러 이벤트를 생성할 때 회원·회차와 독립 좌석 목록을 묶는다.
    private record BatchFixture(Member member, PerformanceTime performanceTime, List<Seat> seats) {
    }
}
