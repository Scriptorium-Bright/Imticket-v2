package org.example.ticket.notification.subscription;

import lombok.RequiredArgsConstructor;
import org.example.ticket.notification.outbox.OutboxWriter;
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
