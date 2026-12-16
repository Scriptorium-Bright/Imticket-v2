package org.example.ticket.notification.subscription;

import lombok.RequiredArgsConstructor;
import org.springframework.boot.autoconfigure.condition.ConditionalOnExpression;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.time.Instant;

/** 설정된 간격으로 판매 알림 도래 작업을 polling한다. */
@Component
@RequiredArgsConstructor
@ConditionalOnExpression("${notification.enabled:true} and ${notification.in-app.scheduler-enabled:true}")
public class SaleReminderScheduler {
    private final SaleReminderDispatcher dispatcher;

    @Scheduled(fixedDelayString = "${notification.in-app.schedule-poll-delay}")
    public void poll() {
        dispatcher.enqueueDue(Instant.now());
    }
}
