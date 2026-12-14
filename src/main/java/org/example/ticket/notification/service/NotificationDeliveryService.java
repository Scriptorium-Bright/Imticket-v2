package org.example.ticket.notification.service;

import io.micrometer.core.instrument.MeterRegistry;
import lombok.RequiredArgsConstructor;
import org.example.ticket.notification.contact.MemberContact;
import org.example.ticket.notification.contact.MemberContactRepository;
import org.example.ticket.notification.event.ReservationConfirmedEvent;
import org.example.ticket.notification.gateway.EmailGateway;
import org.example.ticket.notification.gateway.EmailGatewayFailure;
import org.example.ticket.notification.gateway.EmailMessage;
import org.example.ticket.notification.gateway.SmsGateway;
import org.example.ticket.notification.publisher.NotificationPublisher;
import org.example.ticket.reservation.domain.ReservationStatus;
import org.example.ticket.reservation.repository.ReservationRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.scheduling.concurrent.ThreadPoolTaskScheduler;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.time.Instant;
import java.util.Locale;
import java.util.concurrent.ThreadLocalRandom;

import static org.example.ticket.notification.gateway.EmailGatewayFailure.Kind.PERMANENT;
import static org.example.ticket.notification.gateway.EmailGatewayFailure.Kind.UNKNOWN;

@Service
@RequiredArgsConstructor
@ConditionalOnProperty(name = "notification.enabled", havingValue = "true", matchIfMissing = true)
// 역할: 채널별 수신 자격 확인, 외부 전송, DB 재시도와 DLQ 처리를 연결한다.
public class NotificationDeliveryService {
    private static final Logger log = LoggerFactory.getLogger(NotificationDeliveryService.class);
    private static final Duration MAX_PROVIDER_WAIT = Duration.ofDays(7);

    private final DeliveryTransactions transactions;
    private final ReservationRepository reservationRepository;
    private final EmailGateway gateway;
    private final SmsGateway smsGateway;
    private final MemberContactRepository contacts;

    // 외부 gateway와 DB 상태를 분리해 관리하는 발송 채널이다.
    private enum Channel { EMAIL, SMS }

    private final NotificationPublisher publisher;
    private final MeterRegistry meterRegistry;

    @Value("${notification.email.recipient}")
    private String recipient;

    @Value("${notification.email.test-recipient-enabled}")
    private boolean testRecipientEnabled;

    @Value("${notification.sms.dead-letter-routing-key}")
    private String smsDeadLetterRoutingKey;

    @Value("${notification.dead-letter-exchange}")
    private String deadLetterExchange;

    @Value("${notification.dead-letter-routing-key}")
    private String deadLetterRoutingKey;

    @Value("${notification.outbox.confirm-timeout}")
    private Duration confirmTimeout;

    // 확정 이벤트를 Email delivery 경로로 전달한다.
    public void deliver(ReservationConfirmedEvent event) {
        deliver(event, Channel.EMAIL);
    }

    // 확정 이벤트 타입인 경우에만 SMS delivery를 시작한다.
    public void deliverSms(ReservationConfirmedEvent event) {
        if ("RESERVATION_CONFIRMED".equals(event.eventType())) {
            deliver(event, Channel.SMS);
        }
    }

    // RabbitMQ redelivery 횟수를 Email 운영 지표에 반영한다.
    public void recordRedelivery() {
        count(Channel.EMAIL, "redelivered");
    }

    @Scheduled(fixedDelayString = "${notification.email.delivery.poll-delay}", scheduler = "emailDeliveryScheduler")
    // DB에 예약된 Email 재시도와 DLQ 작업을 polling한다.
    public void processDue() {
        processDue(Channel.EMAIL);
    }

    @Scheduled(fixedDelayString = "${notification.email.delivery.poll-delay}", scheduler = "emailDeliveryScheduler")
    // DB에 예약된 SMS 재시도와 DLQ 작업을 polling한다.
    public void processSmsDue() {
        processDue(Channel.SMS);
    }

    // 연락처 자격, Delivery unique key, 작업 claim을 확인한 다음 전송을 실행한다.
    private void deliver(ReservationConfirmedEvent event, Channel channel) {
        Instant receivedAt = Instant.now();
        boolean confirmation = "RESERVATION_CONFIRMED".equals(event.eventType());
        String kind = confirmation ? "confirmation" : "other";
        String[] tags = {"channel", channel.name(), "kind", kind};
        meterRegistry.timer("notification.consumer.received.age", tags)
                .record(Duration.between(event.occurredAt(), receivedAt));
        var contact = meterRegistry.timer("notification.consumer.contact", tags)
                .record(() -> contacts.findById(event.memberId()).orElse(null));
        boolean eligible = eligible(contact, channel);
        if (!eligible && (channel != Channel.EMAIL || !testRecipientEnabled)) {
            count(channel, "skipped");
            return;
        }
        String recipientKey = eligible ? String.valueOf(event.memberId()) : recipient;
        Long revision = eligible ? revision(contact, channel) : null;
        var claim = meterRegistry.timer("notification.consumer.receive", tags)
                .record(() -> receive(event, channel, recipientKey, revision));
        meterRegistry.timer("notification.consumer.intake", tags)
                .record(Duration.between(receivedAt, Instant.now()));
        if (claim == null) {
            count(channel, "duplicate");
            return;
        }
        send(claim, channel);
    }

    // 채널별 due row를 최대 16개까지 선점하고 전송 또는 DLQ publish를 수행한다.
    private void processDue(Channel channel) {
        for (int i = 0; i < 16; i++) {
            var claim = transactions.claimDue(channel.name(), supportsIdempotency(channel));
            if (claim == null) {
                return;
            }
            if (claim.deadLetter()) {
                reportDeadLetter(claim, channel);
            } else {
                send(claim, channel);
            }
        }
    }

    // 동일 키의 동시 insert에서 unique 충돌이 나면 실패 트랜잭션 종료 후 행을 다시 읽는다.
    private DeliveryTransactions.Claim receive(ReservationConfirmedEvent event, Channel channel,
                                               String recipientKey, Long revision) {
        boolean idempotent = supportsIdempotency(channel);
        try {
            return transactions.receive(event, channel.name(), recipientKey, revision, idempotent);
        } catch (DataIntegrityViolationException possibleConcurrentInsert) {
            // A competing insert can commit while this transaction has no row to lock.
            return transactions.receive(event, channel.name(), recipientKey, revision, idempotent);
        }
    }

    // 발송 직전 연락처 검증·동의와 저장 당시 revision이 그대로인지 재확인한다.
    private String destination(DeliveryTransactions.Claim claim, Channel channel) {
        if (claim.contactRevision() == null) {
            return channel == Channel.EMAIL && testRecipientEnabled ? claim.recipient() : null;
        }
        var contact = contacts.findById(claim.event().memberId()).orElse(null);
        if (!eligible(contact, channel) || claim.contactRevision() != revision(contact, channel)) {
            return null;
        }
        return channel == Channel.EMAIL ? contact.getEmail() : contact.getPhoneE164();
    }

    // 연락처 값, 검증 시각, 채널 동의가 모두 맞는 수신처만 선택한다.
    private static boolean eligible(MemberContact contact, Channel channel) {
        return contact != null && (channel == Channel.EMAIL ? contact.canEmail() : contact.canText());
    }

    // 채널에 해당하는 연락처 revision을 읽어 발송 주소의 변경 여부를 비교한다.
    private static long revision(MemberContact contact, Channel channel) {
        return channel == Channel.EMAIL ? contact.getEmailRevision() : contact.getSmsRevision();
    }

    // 현재 선택된 Email/SMS adapter가 같은 키 재시도를 보장한다고 선언했는지 조회한다.
    private boolean supportsIdempotency(Channel channel) {
        return channel == Channel.EMAIL ? gateway.supportsIdempotentRetry() : smsGateway.supportsIdempotentRetry();
    }

    // 예약·회원·연락처를 검증한 뒤 외부 호출을 하고 소유한 Lease만 ACCEPTED로 갱신한다.
    private void send(DeliveryTransactions.Claim claim, Channel channel) {
        var event = claim.event();
        var reservation = reservationRepository.findById(event.reservationId()).orElse(null);
        if (reservation == null || reservation.getStatus() != ReservationStatus.CONFIRMED
                || !reservation.getMember().getId().equals(event.memberId())) {
            recordFailure(claim, channel, new EmailGatewayFailure(PERMANENT, "RESERVATION_NOT_CONFIRMED", null));
            return;
        }
        String destination = destination(claim, channel);
        if (destination == null) {
            recordFailure(claim, channel, new EmailGatewayFailure(PERMANENT, "CONTACT_UNAVAILABLE", null));
            return;
        }
        String subject = "예매가 확정되었습니다.";
        String body = "예매가 확정되었습니다.\n"
                + "예매번호: " + reservation.getReservationCode() + "\n"
                + "예매 ID: " + reservation.getId();
        String providerMessageId;
        try {
            providerMessageId = channel == Channel.EMAIL
                    ? gateway.send(new EmailMessage(event.eventId(), destination, subject, body))
                    : smsGateway.send(event.eventId(), destination, body);
        } catch (EmailGatewayFailure failure) {
            recordFailure(claim, channel, failure);
            return;
        } catch (RuntimeException failure) {
            recordFailure(claim, channel, new EmailGatewayFailure(UNKNOWN, failure.getClass().getSimpleName(), null));
            return;
        }
        if (transactions.markProviderAccepted(event, claim, providerMessageId)) {
            count(channel, "accepted");
        }
    }

    // 오류의 모호성과 Provider 멱등성을 고려해 retry, UNKNOWN 또는 terminal 상태를 결정한다.
    private void recordFailure(DeliveryTransactions.Claim claim, Channel channel, EmailGatewayFailure failure) {
        boolean ambiguous = failure.kind() == UNKNOWN;
        Duration retryAfter = failure.retryAfter();
        boolean retry = failure.kind() != PERMANENT
                && (!ambiguous || claim.idempotentProvider() && supportsIdempotency(channel))
                && (retryAfter == null || retryAfter.compareTo(MAX_PROVIDER_WAIT) <= 0);
        Instant retryAt = Instant.now().plus(retryDelay(claim.attempts(), retry ? retryAfter : null));
        var status = transactions.markFailure(claim, ambiguous, retry, retryAt, failure.getMessage());
        if (status != null) {
            count(channel, status.name().toLowerCase(Locale.ROOT));
            log.warn("Notification delivery deferred or parked: channel={}, eventId={}, state={}, reason={}",
                    channel, claim.event().eventId(), status, failure.getMessage());
        }
    }

    // 지수 backoff와 Provider Retry-After 중 더 긴 값을 선택하고 jitter를 더한다.
    private static Duration retryDelay(int attempts, Duration retryAfter) {
        long seconds = Math.min(30, 1L << Math.min(attempts - 1, 5));
        Duration backoff = Duration.ofSeconds(seconds)
                .plusMillis(ThreadLocalRandom.current().nextLong(251));
        return retryAfter != null && retryAfter.compareTo(backoff) > 0 ? retryAfter : backoff;
    }

    // 실패 이벤트를 DLX로 발행하고 confirm ACK일 때만 DB의 DLQ 대기 상태를 완료한다.
    private void reportDeadLetter(DeliveryTransactions.Claim claim, Channel channel) {
        String routingKey = channel == Channel.EMAIL ? deadLetterRoutingKey : smsDeadLetterRoutingKey;
        var outcome = publisher.publishTo(claim.event(), deadLetterExchange, routingKey, confirmTimeout)
                .join();
        transactions.finishDeadLetter(claim, outcome == NotificationPublisher.Outcome.ACK);
        count(channel, outcome == NotificationPublisher.Outcome.ACK ? "dead_lettered" : "dead_letter_retry");
    }

    // 채널과 제한된 결과 label로 발송 outcome counter를 증가시킨다.
    private void count(Channel channel, String outcome) {
        meterRegistry.counter("notification." + channel.name().toLowerCase(Locale.ROOT) + ".delivery",
                "outcome", outcome).increment();
    }
}

@Configuration(proxyBeanMethods = false)
@ConditionalOnProperty(name = "notification.enabled", havingValue = "true", matchIfMissing = true)
// 역할: 이메일과 SMS의 DB 재시도 poll을 위한 전용 scheduler를 구성한다.
class EmailDeliverySchedulerConfig {
    @Bean(defaultCandidate = false)
    // 외부 전송을 포함하는 재시도 polling을 두 worker로 실행한다.
    ThreadPoolTaskScheduler emailDeliveryScheduler() {
        var scheduler = new ThreadPoolTaskScheduler();
        scheduler.setPoolSize(2);
        scheduler.setThreadNamePrefix("notification-delivery-retry-");
        return scheduler;
    }
}
