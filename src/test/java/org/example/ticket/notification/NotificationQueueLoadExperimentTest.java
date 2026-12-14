package org.example.ticket.notification;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import io.micrometer.core.instrument.MeterRegistry;
import org.example.ticket.member.domain.Member;
import org.example.ticket.member.domain.MemberRole;
import org.example.ticket.member.repository.MemberRepository;
import org.example.ticket.notification.domain.NotificationDelivery;
import org.example.ticket.notification.domain.NotificationDeliveryStatus;
import org.example.ticket.notification.event.ReservationConfirmedEvent;
import org.example.ticket.notification.repository.NotificationDeliveryRepository;
import org.example.ticket.payment.dto.PaymentPrepareRequest;
import org.example.ticket.payment.dto.PaymentVerifyRequest;
import org.example.ticket.payment.service.PaymentPreparationService;
import org.example.ticket.payment.service.PaymentVerificationService;
import org.example.ticket.performance.domain.Performance;
import org.example.ticket.performance.domain.PerformanceTime;
import org.example.ticket.performance.repository.PerformanceRepository;
import org.example.ticket.performance.repository.PerformanceTimeRepository;
import org.example.ticket.reservation.dto.ReservationRequest;
import org.example.ticket.reservation.service.ReservationBookingService;
import org.example.ticket.seat.domain.Seat;
import org.example.ticket.seat.domain.SeatStatus;
import org.example.ticket.seat.repository.SeatRepository;
import org.example.ticket.venue.domain.SeatGrade;
import org.example.ticket.venue.domain.VenueHall;
import org.example.ticket.venue.repository.VenueHallRepository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.amqp.rabbit.connection.CorrelationData;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.event.ApplicationEvents;
import org.springframework.test.context.event.RecordApplicationEvents;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.stream.Collectors;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;

@ActiveProfiles("test")
@SpringBootTest(properties = {
        "notification.enabled=true",
        "notification.email.gateway=http"
})
@RecordApplicationEvents
@EnabledIfEnvironmentVariable(named = "NOTIFICATION_PERF", matches = "true")
// 역할: 합성 Email batch의 publisher confirm, broker backlog, consumer drain을 계측한다.
class NotificationQueueLoadExperimentTest {

    private static final HttpClient HTTP = HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(2))
            .build();

    @Autowired private MemberRepository memberRepository;
    @Autowired private VenueHallRepository venueHallRepository;
    @Autowired private PerformanceRepository performanceRepository;
    @Autowired private PerformanceTimeRepository performanceTimeRepository;
    @Autowired private SeatRepository seatRepository;
    @Autowired private ReservationBookingService bookingService;
    @Autowired private PaymentPreparationService paymentPreparationService;
    @Autowired private PaymentVerificationService paymentVerificationService;
    @Autowired private NotificationDeliveryRepository deliveryRepository;
    @Autowired private ApplicationEvents applicationEvents;
    @Autowired private RabbitTemplate rabbitTemplate;
    @Autowired private MeterRegistry meterRegistry;
    @Autowired private ObjectMapper objectMapper;

    @Value("${NOTIFICATION_LOAD_COUNT:200}") private int messageCount;
    @Value("${NOTIFICATION_LOAD_DELAY_MS:0}") private int gatewayDelayMs;
    @Value("${NOTIFICATION_CONSUMER_CONCURRENCY:3}") private int consumerConcurrency;
    @Value("${NOTIFICATION_CONSUMER_PREFETCH:10}") private int prefetch;
    @Value("${NOTIFICATION_RABBIT_METRICS_URL:http://127.0.0.1:15692/metrics}") private String rabbitMetricsUrl;
    @Value("${NOTIFICATION_RABBIT_DETAILED_METRICS_URL:http://127.0.0.1:15692/metrics/detailed?family=queue_coarse_metrics}")
    private String rabbitDetailedMetricsUrl;
    @Value("${NOTIFICATION_FAKE_GATEWAY_URL:http://127.0.0.1:18181}") private String fakeGatewayUrl;
    @Value("${NOTIFICATION_LOAD_RESULTS_DIR:docs/imticket_notification_Phases_P0-P6_v2/docs/notification/results/p1}")
    private String resultsDirectory;
    @Value("${notification.email.recipient}") private String recipient;
    @Value("${notification.exchange}") private String exchange;
    @Value("${notification.routing-key}") private String routingKey;

    @Test
    // 합성 batch를 발행해 confirm 지연, 처리 수, Ready/Unacked, 최종 drain과 결과 파일을 측정한다.
    void publishes_synthetic_email_batch_and_measures_confirm_consumer_and_drain() throws Exception {
        assertThat(messageCount).isBetween(1, 50000);
        Fixture fixture = createConfirmedFixture();
        String runPrefix = "p1-" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);
        awaitBrokerEmpty();
        MetricSnapshot rabbitBefore = readRabbitMetrics();
        JsonNode gatewayBefore = readGatewayMetrics(runPrefix);

        Map<String, Instant> eventTimes = new LinkedHashMap<>(messageCount);
        List<CorrelationData> confirms = new ArrayList<>(messageCount);
        ConcurrentLinkedQueue<Long> confirmLatencyMs = new ConcurrentLinkedQueue<>();
        AtomicInteger confirmed = new AtomicInteger();
        AtomicInteger returned = new AtomicInteger();

        AtomicInteger samples = new AtomicInteger();
        AtomicLong maxReady = new AtomicLong();
        AtomicLong maxUnacked = new AtomicLong();
        AtomicLong maxDlqReady = new AtomicLong();
        ScheduledExecutorService sampler = Executors.newSingleThreadScheduledExecutor(task -> {
            Thread thread = new Thread(task, "notification-rabbit-metrics-sampler");
            thread.setDaemon(true);
            return thread;
        });
        sampler.scheduleAtFixedRate(() -> {
            try {
                MetricSnapshot snapshot = readRabbitMetrics();
                maxReady.accumulateAndGet(snapshot.ready(), Math::max);
                maxUnacked.accumulateAndGet(snapshot.unacked(), Math::max);
                maxDlqReady.accumulateAndGet(snapshot.dlqReady(), Math::max);
                samples.incrementAndGet();
            } catch (Exception ignored) {
                // A failed scrape is excluded and counted by the final sample total.
            }
        }, 0, 100, TimeUnit.MILLISECONDS);

        long publishStarted = System.nanoTime();
        try {
            for (int index = 0; index < messageCount; index++) {
                String eventId = runPrefix + "-" + String.format("%05d", index);
                Instant occurredAt = Instant.now();
                ReservationConfirmedEvent event = new ReservationConfirmedEvent(
                        eventId, "TEST_EMAIL", 1, fixture.reservationId(), fixture.memberId(), occurredAt);
                eventTimes.put(eventId, occurredAt);
                CorrelationData correlation = new CorrelationData(eventId);
                long sentAt = System.nanoTime();
                correlation.getFuture().whenComplete((confirm, error) -> {
                    confirmLatencyMs.add(TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - sentAt));
                    if (error != null || confirm == null || !confirm.isAck()) {
                        returned.incrementAndGet();
                    } else {
                        confirmed.incrementAndGet();
                        if (correlation.getReturned() != null) {
                            returned.incrementAndGet();
                        }
                    }
                });
                confirms.add(correlation);
                rabbitTemplate.convertAndSend(exchange, routingKey, event, message -> {
                    message.getMessageProperties().setMessageId(eventId);
                    message.getMessageProperties().setHeader("eventId", eventId);
                    message.getMessageProperties().setHeader("eventType", "TEST_EMAIL");
                    message.getMessageProperties().setHeader("runId", runPrefix);
                    return message;
                }, correlation);
            }
        } finally {
            // Publishing is synchronous at the client API boundary; confirms complete asynchronously.
        }
        long publishFinished = System.nanoTime();
        long publishMs = TimeUnit.NANOSECONDS.toMillis(publishFinished - publishStarted);
        long drainStarted = publishFinished;

        for (CorrelationData correlation : confirms) {
            assertThat(correlation.getFuture().get(60, TimeUnit.SECONDS).isAck()).isTrue();
            assertThat(correlation.getReturned()).isNull();
        }
        long confirmFinished = System.nanoTime();
        long confirmWaitMs = TimeUnit.NANOSECONDS.toMillis(confirmFinished - publishFinished);

        await().atMost(Duration.ofMinutes(5)).until(() -> {
            long accepted = deliveryRepository.countByEventIdStartingWithAndChannelAndRecipientIdAndStatus(
                    runPrefix, "EMAIL", recipient, NotificationDeliveryStatus.ACCEPTED);
            long failed = deliveryRepository.countByEventIdStartingWithAndChannelAndRecipientIdAndStatus(
                    runPrefix, "EMAIL", recipient, NotificationDeliveryStatus.FAILED);
            MetricSnapshot snapshot = readRabbitMetrics();
            return accepted + failed == messageCount || snapshot.dlqReady() > 0;
        });
        await().atMost(Duration.ofMinutes(2)).untilAsserted(() -> {
            MetricSnapshot snapshot = readRabbitMetrics();
            assertThat(snapshot.ready()).isZero();
            assertThat(snapshot.unacked()).isZero();
        });
        long drainFinished = System.nanoTime();
        sampler.shutdownNow();
        sampler.awaitTermination(2, TimeUnit.SECONDS);

        List<NotificationDelivery> deliveries = deliveryRepository
                .findAllByEventIdStartingWithAndChannelAndRecipientId(runPrefix, "EMAIL", recipient);
        long acceptedCount = deliveries.stream()
                .filter(delivery -> delivery.getStatus() == NotificationDeliveryStatus.ACCEPTED).count();
        long failedCount = deliveries.stream()
                .filter(delivery -> delivery.getStatus() == NotificationDeliveryStatus.FAILED).count();
        List<String> failures = deliveries.stream()
                .filter(delivery -> delivery.getStatus() == NotificationDeliveryStatus.FAILED)
                .map(delivery -> delivery.getEventId() + ":" + delivery.getFailureType())
                .sorted()
                .toList();
        List<String> nonAcceptedDeliveries = deliveries.stream()
                .filter(delivery -> delivery.getStatus() != NotificationDeliveryStatus.ACCEPTED)
                .map(delivery -> delivery.getEventId() + ":" + delivery.getStatus() + ":" + delivery.getFailureType())
                .sorted()
                .toList();
        JsonNode gatewayAfter = readGatewayMetrics(runPrefix);

        MetricSnapshot rabbitAfter = readRabbitMetrics();
        long acknowledgedDelta = rabbitAfter.acknowledged() - rabbitBefore.acknowledged();
        long receivedConfirmDelta = rabbitAfter.receivedConfirm() - rabbitBefore.receivedConfirm();

        List<Long> processingMs = deliveries.stream()
                .map(delivery -> Duration.between(delivery.getCreatedAt(), delivery.getUpdatedAt()).toMillis())
                .sorted()
                .toList();
        List<Long> endToEndMs = deliveries.stream()
                .filter(delivery -> delivery.getStatus() == NotificationDeliveryStatus.ACCEPTED)
                .map(delivery -> Math.max(0L, Duration.between(eventTimes.get(delivery.getEventId()),
                        delivery.getUpdatedAt()).toMillis()))
                .sorted()
                .toList();
        MetricSnapshot rabbitFinal = readRabbitMetrics();

        Map<String, Object> summary = new LinkedHashMap<>();
        summary.put("runPrefix", runPrefix);
        summary.put("messages", messageCount);
        summary.put("gatewayDelayMs", gatewayDelayMs);
        summary.put("consumerConcurrency", consumerConcurrency);
        summary.put("prefetch", prefetch);
        summary.put("publishMs", publishMs);
        summary.put("publisherConfirms", confirmed.get());
        summary.put("publisherConfirmWaitMs", confirmWaitMs);
        summary.put("publisherConfirmLatencyP50Ms", percentile(confirmLatencyMs.stream().sorted().toList(), 0.50));
        summary.put("publisherConfirmLatencyP95Ms", percentile(confirmLatencyMs.stream().sorted().toList(), 0.95));
        summary.put("publisherConfirmLatencyP99Ms", percentile(confirmLatencyMs.stream().sorted().toList(), 0.99));
        summary.put("accepted", acceptedCount);
        summary.put("deliveryRows", deliveries.size());
        summary.put("acceptedDeliveryRows", acceptedCount);
        summary.put("failedDeliveryRows", failedCount);
        summary.put("failedEventIds", failures);
        summary.put("nonAcceptedDeliveries", nonAcceptedDeliveries);
        summary.put("acknowledgedDelta", acknowledgedDelta);
        summary.put("receivedConfirmDelta", receivedConfirmDelta);
        summary.put("maxQueueReady", maxReady.get());
        summary.put("maxQueueUnacked", maxUnacked.get());
        summary.put("maxDeadLetterQueueReady", maxDlqReady.get());
        summary.put("rabbitMetricSamples", samples.get());
        summary.put("drainMs", TimeUnit.NANOSECONDS.toMillis(drainFinished - drainStarted));
        summary.put("consumerProcessingP50Ms", percentile(processingMs, 0.50));
        summary.put("consumerProcessingP95Ms", percentile(processingMs, 0.95));
        summary.put("consumerProcessingP99Ms", percentile(processingMs, 0.99));
        summary.put("eventToAcceptedP50Ms", percentile(endToEndMs, 0.50));
        summary.put("eventToAcceptedP95Ms", percentile(endToEndMs, 0.95));
        summary.put("eventToAcceptedP99Ms", percentile(endToEndMs, 0.99));
        summary.put("gatewayRequestsStarted", gatewayAfter.path("requests_started").asInt());
        summary.put("gatewayAccepted", gatewayAfter.path("accepted").asInt());
        summary.put("gatewayDuplicateRequests", gatewayAfter.path("duplicate_requests").asInt());
        summary.put("queueReadyAtEnd", rabbitFinal.ready());
        summary.put("queueUnackedAtEnd", rabbitFinal.unacked());
        summary.put("deadLetterQueueReadyAtEnd", rabbitFinal.dlqReady());
        summary.put("gatewayBeforeAccepted", gatewayBefore.path("accepted").asInt());
        writeArtifacts(runPrefix, summary, deliveries, eventTimes);
        System.out.println("P1_RUN " + objectMapper.writeValueAsString(summary));

        assertThat(deliveries).hasSize(messageCount);
        assertThat(nonAcceptedDeliveries).as("eventId:status:failureType").isEmpty();
        assertThat(gatewayAfter.path("configured_delay_ms").asInt()).isEqualTo(gatewayDelayMs);
        assertThat(gatewayAfter.path("requests_started").asInt()).isEqualTo(messageCount);
        assertThat(gatewayAfter.path("accepted").asInt()).isEqualTo(messageCount);
        assertThat(gatewayAfter.path("duplicate_requests").asInt()).isZero();
        assertThat(confirmed.get()).isEqualTo(messageCount);
        assertThat(returned.get()).isZero();
        assertThat(acknowledgedDelta).isEqualTo(messageCount);
        assertThat(receivedConfirmDelta).isEqualTo(messageCount);
        assertThat(rabbitFinal.dlqReady()).isZero();
    }

    // Email 소비자가 예약 상태를 확인할 수 있도록 합성 확정 예약 fixture를 저장한다.
    private Fixture createConfirmedFixture() {
        Member member = memberRepository.save(Member.builder()
                .username("notification-p1-" + UUID.randomUUID())
                .passwordHash("not-used-in-service-test")
                .role(MemberRole.MEMBER)
                .build());
        VenueHall hall = venueHallRepository.save(VenueHall.builder()
                .name("notification-p1-hall-" + UUID.randomUUID())
                .build());
        Performance performance = performanceRepository.save(Performance.builder()
                .title("notification-p1-performance-" + UUID.randomUUID())
                .build());
        PerformanceTime time = performanceTimeRepository.save(PerformanceTime.builder()
                .performance(performance)
                .venueHall(hall)
                .startsAt(LocalDateTime.now().plusDays(1))
                .build());
        Seat seat = seatRepository.save(Seat.builder()
                .performanceTime(time)
                .section("P1")
                .rowNumber(1)
                .seatNumber(1)
                .grade(SeatGrade.R)
                .price(10000)
                .status(SeatStatus.AVAILABLE)
                .build());
        var reservation = bookingService.preReserve(
                member.getId(), "notification-p1-reservation-" + UUID.randomUUID(),
                new ReservationRequest(time.getId(), List.of(seat.getId())));
        var payment = paymentPreparationService.prepare(
                member.getId(), "notification-p1-payment-" + UUID.randomUUID(),
                new PaymentPrepareRequest(reservation.id()));
        paymentVerificationService.verify(
                member.getId(), payment.paymentOrderId(), new PaymentVerifyRequest(payment.providerPaymentId()));
        ReservationConfirmedEvent businessEvent = applicationEvents.stream(ReservationConfirmedEvent.class)
                .filter(event -> event.reservationId().equals(reservation.id()))
                .findFirst()
                .orElseThrow();
        await().atMost(Duration.ofSeconds(30)).untilAsserted(() -> {
            var delivery = deliveryRepository.findByEventIdAndChannelAndRecipientId(
                    businessEvent.eventId(), "EMAIL", recipient).orElseThrow();
            assertThat(delivery.getStatus()).isEqualTo(NotificationDeliveryStatus.ACCEPTED);
        });
        return new Fixture(member.getId(), reservation.id());
    }

    // Ready/Unacked가 0이 될 때까지 기다려 drain 종료 시점을 판정한다.
    private void awaitBrokerEmpty() {
        await().atMost(Duration.ofSeconds(20)).untilAsserted(() -> {
            MetricSnapshot metrics = readRabbitMetrics();
            assertThat(metrics.ready()).isZero();
            assertThat(metrics.unacked()).isZero();
            assertThat(metrics.dlqReady()).isZero();
        });
    }

    // RabbitMQ Prometheus endpoint에서 관련 queue 누적 상태를 추출한다.
    private MetricSnapshot readRabbitMetrics() {
        try {
            HttpRequest request = HttpRequest.newBuilder(URI.create(rabbitMetricsUrl)).GET().build();
            HttpResponse<String> response = HTTP.send(request, HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() != 200) {
                throw new IllegalStateException("Rabbit metrics returned HTTP " + response.statusCode());
            }
            String body = response.body();
            String detailed = readText(rabbitDetailedMetricsUrl);
            return new MetricSnapshot(
                    labeledMetric(detailed, "rabbitmq_detailed_queue_messages_ready", "notification.email"),
                    labeledMetric(detailed, "rabbitmq_detailed_queue_messages_unacked", "notification.email"),
                    labeledMetric(detailed, "rabbitmq_detailed_queue_messages_ready", "notification.email.dlq"),
                    sumMetric(body, "rabbitmq_global_messages_acknowledged_total"),
                    sumMetric(body, "rabbitmq_global_messages_received_confirm_total")
            );
        } catch (Exception exception) {
            throw new IllegalStateException("Could not scrape RabbitMQ Prometheus metrics.", exception);
        }
    }

    // Prometheus exposition에서 queue label이 일치하는 특정 metric 값을 찾는다.
    private long labeledMetric(String exposition, String name, String queueName) {
        for (String line : exposition.split("\\R")) {
            if (line.startsWith(name + "{") && line.contains("queue=\"" + queueName + "\"")) {
                return (long) Double.parseDouble(line.substring(line.lastIndexOf(' ') + 1));
            }
        }
        return 0;
    }

    // HTTP metrics endpoint에서 원문 exposition 또는 JSON을 읽는다.
    private String readText(String url) throws Exception {
        HttpRequest request = HttpRequest.newBuilder(URI.create(url)).GET().build();
        HttpResponse<String> response = HTTP.send(request, HttpResponse.BodyHandlers.ofString());
        if (response.statusCode() != 200) {
            throw new IllegalStateException("Rabbit detailed metrics returned HTTP " + response.statusCode());
        }
        return response.body();
    }

    // Prometheus exposition에 반복 출력된 동일 이름 metric을 합산한다.
    private long sumMetric(String exposition, String name) {
        long total = 0;
        for (String line : exposition.split("\\R")) {
            if (line.startsWith(name + " ") || line.startsWith(name + "{")) {
                String value = line.substring(line.lastIndexOf(' ') + 1);
                total += (long) Double.parseDouble(value);
            }
        }
        return total;
    }

    // Fake Gateway에서 실험 prefix에 해당하는 수락·요청 통계를 읽는다.
    private JsonNode readGatewayMetrics(String prefix) {
        try {
            HttpRequest request = HttpRequest.newBuilder(
                    URI.create(fakeGatewayUrl + "/metrics?prefix=" + prefix)).GET().build();
            HttpResponse<String> response = HTTP.send(request, HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() != 200) {
                throw new IllegalStateException("Fake gateway metrics returned HTTP " + response.statusCode());
            }
            return objectMapper.readTree(response.body());
        } catch (Exception exception) {
            throw new IllegalStateException("Could not read fake gateway metrics.", exception);
        }
    }

    // 정렬된 측정 표본에 실험 harness에서 정한 nearest-rank 백분위수를 적용한다.
    private long percentile(List<Long> sorted, double quantile) {
        if (sorted.isEmpty()) {
            return 0;
        }
        int index = Math.max(0, (int) Math.ceil(quantile * sorted.size()) - 1);
        return sorted.get(index);
    }

    // 실험 설정·측정·broker 상태·Gateway 대사를 JSON artifact로 저장한다.
    private void writeArtifacts(
            String runPrefix,
            Map<String, Object> summary,
            List<NotificationDelivery> deliveries,
            Map<String, Instant> eventTimes
    ) throws Exception {
        Path directory = Path.of(resultsDirectory);
        Files.createDirectories(directory);
        Files.writeString(directory.resolve(runPrefix + ".json"),
                objectMapper.writerWithDefaultPrettyPrinter().writeValueAsString(summary) + "\n",
                StandardCharsets.UTF_8);
        List<NotificationDelivery> sorted = deliveries.stream()
                .sorted(Comparator.comparing(NotificationDelivery::getEventId))
                .toList();
        StringBuilder csv = new StringBuilder("eventId,status,failureType,occurredAt,deliveryCreatedAt,updatedAt,consumerProcessingMs,eventToAcceptedMs\n");
        for (NotificationDelivery delivery : sorted) {
            Instant occurredAt = eventTimes.get(delivery.getEventId());
            long processingMs = Duration.between(delivery.getCreatedAt(), delivery.getUpdatedAt()).toMillis();
            long endToEndMs = Math.max(0, Duration.between(occurredAt, delivery.getUpdatedAt()).toMillis());
            csv.append(delivery.getEventId()).append(',')
                    .append(delivery.getStatus()).append(',')
                    .append(delivery.getFailureType() == null ? "" : delivery.getFailureType()).append(',')
                    .append(occurredAt).append(',')
                    .append(delivery.getCreatedAt()).append(',')
                    .append(delivery.getUpdatedAt()).append(',')
                    .append(processingMs).append(',')
                    .append(endToEndMs).append('\n');
        }
        Files.writeString(directory.resolve(runPrefix + ".csv"), csv, StandardCharsets.UTF_8);
    }

    // 합성 Email 작업이 발송 전 예약 상태를 확인할 수 있도록 저장한 ID다.
    private record Fixture(Long memberId, Long reservationId) {
    }

    // 한 시점의 broker queue와 consumer 처리 누적값을 함께 보존한다.
    private record MetricSnapshot(long ready, long unacked, long dlqReady, long acknowledged, long receivedConfirm) {
    }
}
