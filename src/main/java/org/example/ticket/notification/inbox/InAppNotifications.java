package org.example.ticket.notification.inbox;

import jakarta.persistence.EntityManager;
import jakarta.persistence.LockModeType;
import lombok.RequiredArgsConstructor;
import org.example.ticket.member.domain.Member;
import org.example.ticket.notification.event.InAppEvent;
import org.example.ticket.notification.event.ReservationConfirmedEvent;
import org.example.ticket.notification.subscription.NotificationSubscription;
import org.example.ticket.notification.subscription.NotificationSubscriptionRepository;
import org.example.ticket.performance.repository.PerformanceTimeRepository;
import org.example.ticket.reservation.domain.ReservationStatus;
import org.example.ticket.reservation.repository.ReservationRepository;
import org.example.ticket.seat.domain.SeatStatus;
import org.example.ticket.seat.repository.SeatRepository;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.HashSet;

@Service
@RequiredArgsConstructor
// 역할: 상태 이벤트와 구독 이벤트를 본인 알림함 행으로 변환한다.
public class InAppNotifications {
    private static final PageRequest FANOUT_PAGE = PageRequest.of(0, 200);
    private static final Duration SEAT_EVENT_TTL = Duration.ofMinutes(2);
    private static final Duration SALE_EVENT_TTL = Duration.ofMinutes(15);

    private final NotificationInboxRepository inbox;
    private final ReservationRepository reservations;
    private final NotificationSubscriptionRepository subscriptions;
    private final PerformanceTimeRepository times;
    private final SeatRepository seats;
    private final EntityManager entityManager;

    @Transactional
    // 예약이 현재 CONFIRMED이고 이벤트 회원과 예약 소유자가 일치할 때만 inbox 행을 쓴다.
    public void confirmed(ReservationConfirmedEvent event) {
        if (!"RESERVATION_CONFIRMED".equals(event.eventType())) {
            return;
        }
        var reservation = reservations.findById(event.reservationId()).orElse(null);
        if (reservation != null && reservation.getStatus() == ReservationStatus.CONFIRMED
                && reservation.getMember().getId().equals(event.memberId())) {
            writeForMember(event.memberId(), event.eventId(), event.eventType(),
                    "예매 확정", "예매와 결제가 완료되었습니다.", event.reservationId());
        }
    }

    @Transactional
    // 지원하는 만료·환불 대기 type만 회원별 문구로 저장한다.
    public void reservationStatus(InAppEvent event) {
        switch (event.type()) {
            case RESERVATION_EXPIRED -> writeForMember(event.memberId(), event.eventId(), event.eventType(),
                    "예매 만료", "결제 대기 시간이 지나 예매가 만료되었습니다.", event.reservationId());
            case REFUND_PENDING -> writeForMember(event.memberId(), event.eventId(), event.eventType(),
                    "환불 처리 대기", "만료된 예매의 결제가 확인되어 환불 처리를 기다리고 있습니다.", event.reservationId());
            default -> throw new IllegalArgumentException("Not a reservation status event.");
        }
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    // 이벤트 TTL과 현재 좌석 상태를 확인하고 구독 대상 최대 200명을 중복 방지해 저장한다.
    public long releasedPage(InAppEvent event, long afterId) {
        if (Instant.now().isAfter(event.occurredAt().plus(SEAT_EVENT_TTL)) || event.seatIds().isEmpty()
                || !seats.existsByPerformanceTimeIdAndIdInAndStatus(
                        event.performanceTimeId(), event.seatIds(), SeatStatus.AVAILABLE)) {
            return 0;
        }
        var page = subscriptions.lockActivePage(event.performanceTimeId(), NotificationSubscription.Type.SEATS_RELEASED,
                afterId, event.occurredAt(), FANOUT_PAGE);
        if (page.isEmpty()) {
            return 0;
        }
        var memberIds = page.stream().map(NotificationSubscription::getMemberId).toList();
        var existing = new HashSet<>(inbox.existingRecipients(event.eventId(), memberIds));
        inbox.saveAll(memberIds.stream().filter(memberId -> !existing.contains(memberId))
                .map(memberId -> new NotificationInbox(memberId, event.eventId(), event.eventType(),
                        "반환된 좌석", "구독한 공연 회차에 반환된 좌석이 있습니다. 현재 좌석을 확인해 주세요.",
                        null, event.performanceTimeId(), null)).toList());
        return page.size() == FANOUT_PAGE.getPageSize() ? page.getLast().getId() : 0;
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    // 판매 버전·구독 세대·시각을 재검증하고 유효 창 안의 회원 알림만 저장한다.
    public void saleOpening(InAppEvent event) {
        var time = times.lockById(event.performanceTimeId()).orElse(null);
        if (time == null || time.saleVersion() != event.saleVersion() || !event.saleOpensAt().equals(time.getSaleOpensAt())) {
            return;
        }
        var subscription = subscriptions.lockById(event.subscriptionId()).orElse(null);
        if (subscription == null || !subscription.isActive()
                || subscription.getType() != NotificationSubscription.Type.SALE_OPENING
                || subscription.getGeneration() != event.subscriptionVersion()
                || !subscription.getMemberId().equals(event.memberId())
                || !subscription.getPerformanceTimeId().equals(event.performanceTimeId())
                || subscription.getLeadMinutes() != event.leadMinutes()) {
            return;
        }
        Instant now = Instant.now();
        Instant triggerAt = event.saleOpensAt().minus(event.leadMinutes(), ChronoUnit.MINUTES);
        if (now.isBefore(triggerAt) || now.isAfter(triggerAt.plus(SALE_EVENT_TTL))
                || event.leadMinutes() > 0 && !now.isBefore(event.saleOpensAt())) {
            return;
        }
        if (!inbox.existsByMemberIdAndEventId(event.memberId(), event.eventId())) {
            inbox.save(new NotificationInbox(event.memberId(), event.eventId(), event.eventType(),
                    "티켓 판매 오픈", event.leadMinutes() == 0 ? "티켓 판매가 시작되었습니다."
                    : "티켓 판매 시작 " + event.leadMinutes() + "분 전입니다.",
                    null, event.performanceTimeId(), event.saleOpensAt()));
        }
    }

    // 회원 행과 event 중복 여부를 확인한 다음 예약 상태 알림을 저장한다.
    private void writeForMember(Long memberId, String eventId, String type, String title, String body, Long reservationId) {
        if (entityManager.find(Member.class, memberId, LockModeType.PESSIMISTIC_WRITE) != null
                && !inbox.existsByMemberIdAndEventId(memberId, eventId)) {
            inbox.save(new NotificationInbox(memberId, eventId, type, title, body, reservationId, null, null));
        }
    }
}
