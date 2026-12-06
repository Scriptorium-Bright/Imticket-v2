package org.example.ticket.notification.outbox;

import org.springframework.boot.autoconfigure.condition.ConditionalOnExpression;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.concurrent.ThreadPoolTaskScheduler;

@Configuration(proxyBeanMethods = false)
@ConditionalOnExpression("${notification.enabled:true} and ${notification.outbox.relay-enabled:true}")
class OutboxSchedulerConfig {
    @Bean(defaultCandidate = false)
    ThreadPoolTaskScheduler notificationOutboxScheduler() {
        var scheduler = new ThreadPoolTaskScheduler();
        scheduler.setThreadNamePrefix("notification-outbox-");
        return scheduler;
    }
}
