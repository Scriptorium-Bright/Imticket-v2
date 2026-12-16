package org.example.ticket.notification.subscription;

import org.example.ticket.notification.constant.NotificationSubscriptionType;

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
// 역할: 구독 상태와 판매 일정 generation/version을 일관되게 갱신한다.
class NotificationSubscriptionService {
    private static final Set<Integer> SALE_LEAD_MINUTES = Set.of(0, 10, 60, 1440);
    private static final PageRequest PAGE = PageRequest.of(0, 200);

    private final PerformanceTimeRepository performanceTimes;
    private final NotificationSubscriptionRepository subscriptions;
    private final NotificationScheduleRepository schedules;

    @Transactional
    // 지원하는 offset과 회차를 확인한 뒤 구독 generation 및 필요 schedule을 갱신한다.
    public void update(Long memberId, Long timeId, NotificationSubscriptionType type, int leadMinutes, boolean active) {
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
        if (type == NotificationSubscriptionType.SALE_OPENING) {
            replaceSchedule(subscription, time, now);
        }
    }

    @Transactional
    // 미래 판매 시각을 저장하고 활성 판매 알림 구독의 예약을 페이지별로 교체한다.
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
            var page = subscriptions.lockActivePage(timeId, NotificationSubscriptionType.SALE_OPENING, afterId, now, PAGE);
            for (var subscription : page) {
                replaceSchedule(subscription, time, now);
                afterId = subscription.getId();
            }
            if (page.size() < PAGE.getPageSize()) {
                return;
            }
        }
    }

    // 구독별 일정 행을 잠근 뒤 최신 버전과 도래 시각을 저장한다.
    private void replaceSchedule(NotificationSubscription subscription, PerformanceTime time, Instant now) {
        var schedule = schedules.lockById(subscription.getId())
                .orElseGet(() -> new NotificationSchedule(subscription.getId()));
        schedule.replace(subscription, time, now);
        schedules.save(schedule);
    }

    // 회차 상태를 변경할 수 있도록 행 잠금으로 가져오거나 404를 낸다.
    private PerformanceTime loadTime(Long timeId) {
        return performanceTimes.lockById(timeId).orElseThrow(() ->
                new BusinessException(HttpStatus.NOT_FOUND, "PERFORMANCE_TIME_NOT_FOUND", "공연 회차를 찾을 수 없습니다."));
    }

    // 알림 타입이 허용된 시간 offset만 사용하는지 검증한다.
    private void validateLead(NotificationSubscriptionType type, int leadMinutes) {
        if (type == NotificationSubscriptionType.SEATS_RELEASED && leadMinutes != 0
                || type == NotificationSubscriptionType.SALE_OPENING && !SALE_LEAD_MINUTES.contains(leadMinutes)) {
            throw new BusinessException(HttpStatus.BAD_REQUEST, "INVALID_NOTIFICATION_LEAD_TIME", "지원하는 알림 시점을 입력해 주세요.");
        }
    }
}
