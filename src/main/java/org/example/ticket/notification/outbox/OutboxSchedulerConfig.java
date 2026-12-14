package org.example.ticket.notification.outbox;

import org.springframework.boot.autoconfigure.condition.ConditionalOnExpression;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.concurrent.ThreadPoolTaskScheduler;

@Configuration(proxyBeanMethods = false)
@ConditionalOnExpression("${notification.enabled:true} and ${notification.outbox.relay-enabled:true}")
// 역할: Outbox poll 작업 전용 Spring scheduler를 구성한다.
class OutboxSchedulerConfig {
    @Bean(defaultCandidate = false)
    // 다른 scheduled 작업과 Outbox polling의 실행 자원을 분리한다.
    ThreadPoolTaskScheduler notificationOutboxScheduler() {
        var scheduler = new ThreadPoolTaskScheduler();
        scheduler.setThreadNamePrefix("notification-outbox-");
        return scheduler;
    }
}
