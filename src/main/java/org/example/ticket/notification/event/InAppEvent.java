package org.example.ticket.notification.event;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

// 역할: 예약 상태, 반환 좌석, 판매 시작 알림의 버전 있는 메시지 계약이다.
public record InAppEvent(
        String eventId, Type type, Instant occurredAt, Long memberId, Long reservationId,
        Long performanceTimeId, List<Long> seatIds, Long subscriptionId, Long saleVersion,
        Long subscriptionVersion, Integer leadMinutes, Instant saleOpensAt
) implements NotificationEvent {
    // Consumer가 수신 후 상태 검증과 inbox 처리기를 고르는 업무 이벤트 종류다.
    public enum Type { RESERVATION_EXPIRED, REFUND_PENDING, SEATS_RELEASED, SALE_OPENING }

    @Override
    // Outbox·AMQP 공통 인터페이스에 인앱 enum 이름을 event type으로 제공한다.
    public String eventType() {
        return type.name();
    }

    @Override
    // 현재 인앱 payload 스키마 버전을 반환한다.
    public int eventVersion() {
        return 1;
    }

    // 예약 만료 또는 환불 대기 단일 회원 알림 이벤트를 만든다.
    public static InAppEvent reservation(Type type, Long memberId, Long reservationId, Instant now) {
        return new InAppEvent(UUID.randomUUID().toString(), type, now, memberId, reservationId, null,
                List.of(), null, null, null, null, null);
    }

    // 반환된 좌석 ID 목록을 불변 복사해 fanout 이벤트로 만든다.
    public static InAppEvent released(Long memberId, Long reservationId, Long timeId, List<Long> seats, Instant now) {
        return new InAppEvent(UUID.randomUUID().toString(), Type.SEATS_RELEASED, now, memberId, reservationId,
                timeId, List.copyOf(seats), null, null, null, null, null);
    }

    // 구독 세대·판매 일정 세대를 포함한 예약 판매 시작 이벤트를 만든다.
    public static InAppEvent sale(String eventId, Instant now, Long memberId, Long timeId, Long subscriptionId,
                                  long saleVersion, long subscriptionVersion, int leadMinutes, Instant opensAt) {
        return new InAppEvent(eventId, Type.SALE_OPENING, now, memberId, null, timeId, List.of(), subscriptionId,
                saleVersion, subscriptionVersion, leadMinutes, opensAt);
    }
}
