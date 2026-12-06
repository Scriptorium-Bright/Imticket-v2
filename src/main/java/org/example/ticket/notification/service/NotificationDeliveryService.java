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
public class NotificationDeliveryService {
    private static final Logger log = LoggerFactory.getLogger(NotificationDeliveryService.class);
    private static final Duration MAX_PROVIDER_WAIT = Duration.ofDays(7);

    private final DeliveryTransactions transactions;
    private final ReservationRepository reservationRepository;
    private final EmailGateway gateway;
    private final SmsGateway smsGateway;
    private final MemberContactRepository contacts;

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

    public void deliver(ReservationConfirmedEvent event) {
        deliver(event, Channel.EMAIL);
    }

    public void deliverSms(ReservationConfirmedEvent event) {
        if ("RESERVATION_CONFIRMED".equals(event.eventType())) {
            deliver(event, Channel.SMS);
        }
    }

    public void recordRedelivery() {
        count(Channel.EMAIL, "redelivered");
    }

    @Scheduled(fixedDelayString = "${notification.email.delivery.poll-delay}", scheduler = "emailDeliveryScheduler")
    public void processDue() {
        processDue(Channel.EMAIL);
    }

    @Scheduled(fixedDelayString = "${notification.email.delivery.poll-delay}", scheduler = "emailDeliveryScheduler")
    public void processSmsDue() {
        processDue(Channel.SMS);
    }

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

    private static boolean eligible(MemberContact contact, Channel channel) {
        return contact != null && (channel == Channel.EMAIL ? contact.canEmail() : contact.canText());
    }

    private static long revision(MemberContact contact, Channel channel) {
        return channel == Channel.EMAIL ? contact.getEmailRevision() : contact.getSmsRevision();
    }

    private boolean supportsIdempotency(Channel channel) {
        return channel == Channel.EMAIL ? gateway.supportsIdempotentRetry() : smsGateway.supportsIdempotentRetry();
    }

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

    private static Duration retryDelay(int attempts, Duration retryAfter) {
        long seconds = Math.min(30, 1L << Math.min(attempts - 1, 5));
        Duration backoff = Duration.ofSeconds(seconds)
                .plusMillis(ThreadLocalRandom.current().nextLong(251));
        return retryAfter != null && retryAfter.compareTo(backoff) > 0 ? retryAfter : backoff;
    }

    private void reportDeadLetter(DeliveryTransactions.Claim claim, Channel channel) {
        String routingKey = channel == Channel.EMAIL ? deadLetterRoutingKey : smsDeadLetterRoutingKey;
        var outcome = publisher.publishTo(claim.event(), deadLetterExchange, routingKey, confirmTimeout)
                .join();
        transactions.finishDeadLetter(claim, outcome == NotificationPublisher.Outcome.ACK);
        count(channel, outcome == NotificationPublisher.Outcome.ACK ? "dead_lettered" : "dead_letter_retry");
    }

    private void count(Channel channel, String outcome) {
        meterRegistry.counter("notification." + channel.name().toLowerCase(Locale.ROOT) + ".delivery",
                "outcome", outcome).increment();
    }
}

@Configuration(proxyBeanMethods = false)
@ConditionalOnProperty(name = "notification.enabled", havingValue = "true", matchIfMissing = true)
class EmailDeliverySchedulerConfig {
    @Bean(defaultCandidate = false)
    ThreadPoolTaskScheduler emailDeliveryScheduler() {
        var scheduler = new ThreadPoolTaskScheduler();
        scheduler.setPoolSize(2);
        scheduler.setThreadNamePrefix("notification-delivery-retry-");
        return scheduler;
    }
}
