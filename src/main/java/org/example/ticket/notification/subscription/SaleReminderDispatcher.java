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
// 역할: 도래한 판매 예약을 Outbox에 넣어 프로세스 종료 뒤에도 발행 가능하게 한다.
public class SaleReminderDispatcher {
    private final NotificationScheduleRepository schedules;
    private final OutboxWriter outbox;

    @Transactional(isolation = Isolation.READ_COMMITTED)
    // due schedule을 잠근 transaction 안에서 Outbox event로 저장해 claim 경쟁과 발행 유실을 줄인다.
    public int enqueueDue(Instant now) {
        var due = schedules.lockDue(now, 100);
        due.forEach(schedule -> outbox.enqueue(schedule.enqueue(now), null));
        return due.size();
    }
}

@Component
@RequiredArgsConstructor
@ConditionalOnExpression("${notification.enabled:true} and ${notification.in-app.scheduler-enabled:true}")
// 역할: 설정된 간격으로 판매 알림 도래 작업을 polling한다.
class SaleReminderScheduler {
    private final SaleReminderDispatcher dispatcher;

    @Scheduled(fixedDelayString = "${notification.in-app.schedule-poll-delay}")
    // 스케줄러 호출 시각을 도래 event 생성기에 전달한다.
    public void poll() {
        dispatcher.enqueueDue(Instant.now());
    }
}
