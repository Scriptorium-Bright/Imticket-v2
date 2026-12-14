package org.example.ticket.reservation.service;

import lombok.RequiredArgsConstructor;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;

/** 주기적으로 만료 후보를 처리 서비스에 넘기는 스케줄 진입점이다. */
@Component
@RequiredArgsConstructor
@ConditionalOnProperty(name = "reservation.expiration.scheduler-enabled", havingValue = "true", matchIfMissing = true)
public class ReservationExpirationScheduler {
    private final ReservationExpirationService expirationService;

    /** 기본 30초 간격으로 최대 1,000건의 만료 배치를 요청한다. */
    @Scheduled(fixedDelayString = "${reservation.expiration.fixed-delay:30s}")
    public void expire() {
        expirationService.expire(LocalDateTime.now(), 1000);
    }
}
