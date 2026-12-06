package org.example.ticket.notification.subscription;

import lombok.RequiredArgsConstructor;
import org.example.ticket.notification.outbox.OutboxWriter;
import org.springframework.boot.autoconfigure.condition.ConditionalOnExpression;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;

@Service
@RequiredArgsConstructor
public class SaleReminderDispatcher {
    private final NotificationScheduleRepository schedules;
    private final OutboxWriter outbox;

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public int enqueueDue(Instant now) {
        var due = schedules.lockDue(now, 100);
        due.forEach(schedule -> outbox.enqueue(schedule.enqueue(now), null));
        return due.size();
    }
}

@Component
@RequiredArgsConstructor
@ConditionalOnExpression("${notification.enabled:true} and ${notification.in-app.scheduler-enabled:true}")
class SaleReminderScheduler {
    private final SaleReminderDispatcher dispatcher;

    @Scheduled(fixedDelayString = "${notification.in-app.schedule-poll-delay}")
    public void poll() {
        dispatcher.enqueueDue(Instant.now());
    }
}
