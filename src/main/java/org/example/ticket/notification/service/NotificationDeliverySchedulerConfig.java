package org.example.ticket.notification.service;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.concurrent.ThreadPoolTaskScheduler;

/** Email·SMS 재시도 작업이 사용할 전용 scheduler를 구성한다. */
@Configuration(proxyBeanMethods = false)
@ConditionalOnProperty(name = "notification.enabled", havingValue = "true", matchIfMissing = true)
class NotificationDeliverySchedulerConfig {
    @Bean(defaultCandidate = false)
    ThreadPoolTaskScheduler emailDeliveryScheduler() {
        var scheduler = new ThreadPoolTaskScheduler();
        scheduler.setPoolSize(2);
        scheduler.setThreadNamePrefix("notification-delivery-retry-");
        return scheduler;
    }
}
