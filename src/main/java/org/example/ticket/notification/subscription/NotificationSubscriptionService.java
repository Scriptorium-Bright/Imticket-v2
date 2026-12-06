package org.example.ticket.notification.subscription;

import lombok.RequiredArgsConstructor;
import org.example.ticket.common.exception.BusinessException;
import org.example.ticket.performance.domain.PerformanceTime;
import org.example.ticket.performance.repository.PerformanceTimeRepository;
import org.springframework.data.domain.PageRequest;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.Objects;
import java.util.Set;

@Service
@RequiredArgsConstructor
class NotificationSubscriptionService {
    private static final Set<Integer> SALE_LEAD_MINUTES = Set.of(0, 10, 60, 1440);
    private static final PageRequest PAGE = PageRequest.of(0, 200);

    private final PerformanceTimeRepository performanceTimes;
    private final NotificationSubscriptionRepository subscriptions;
    private final NotificationScheduleRepository schedules;

    @Transactional
    public void update(Long memberId, Long timeId, NotificationSubscription.Type type, int leadMinutes, boolean active) {
        validateLead(type, leadMinutes);
        var time = loadTime(timeId);
        Instant now = Instant.now();
        var subscription = subscriptions.lockKey(memberId, timeId, type, leadMinutes).orElse(null);
        if (subscription == null) {
            if (!active) {
                return;
            }
            subscription = new NotificationSubscription(memberId, timeId, type, leadMinutes);
        } else if (subscription.isActive() == active) {
            return;
        }
        subscription.setActive(active, now);
        subscriptions.save(subscription);
        if (type == NotificationSubscription.Type.SALE_OPENING) {
            replaceSchedule(subscription, time, now);
        }
    }

    @Transactional
    public void reschedule(Long timeId, Instant opensAt) {
        var time = loadTime(timeId);
        opensAt = opensAt.truncatedTo(ChronoUnit.MICROS);
        if (Objects.equals(time.getSaleOpensAt(), opensAt)) {
            return;
        }
        Instant now = Instant.now();
        if (!opensAt.isAfter(now)) {
            throw new BusinessException(HttpStatus.BAD_REQUEST, "SALE_OPENS_IN_PAST", "미래의 판매 시작 시각을 입력해 주세요.");
        }
        time.rescheduleSale(opensAt);
        long afterId = 0;
        while (true) {
            var page = subscriptions.lockActivePage(timeId, NotificationSubscription.Type.SALE_OPENING, afterId, now, PAGE);
            for (var subscription : page) {
                replaceSchedule(subscription, time, now);
                afterId = subscription.getId();
            }
            if (page.size() < PAGE.getPageSize()) {
                return;
            }
        }
    }

    private void replaceSchedule(NotificationSubscription subscription, PerformanceTime time, Instant now) {
        var schedule = schedules.lockById(subscription.getId())
                .orElseGet(() -> new NotificationSchedule(subscription.getId()));
        schedule.replace(subscription, time, now);
        schedules.save(schedule);
    }

    private PerformanceTime loadTime(Long timeId) {
        return performanceTimes.lockById(timeId).orElseThrow(() ->
                new BusinessException(HttpStatus.NOT_FOUND, "PERFORMANCE_TIME_NOT_FOUND", "공연 회차를 찾을 수 없습니다."));
    }

    private void validateLead(NotificationSubscription.Type type, int leadMinutes) {
        if (type == NotificationSubscription.Type.SEATS_RELEASED && leadMinutes != 0
                || type == NotificationSubscription.Type.SALE_OPENING && !SALE_LEAD_MINUTES.contains(leadMinutes)) {
            throw new BusinessException(HttpStatus.BAD_REQUEST, "INVALID_NOTIFICATION_LEAD_TIME", "지원하는 알림 시점을 입력해 주세요.");
        }
    }
}
