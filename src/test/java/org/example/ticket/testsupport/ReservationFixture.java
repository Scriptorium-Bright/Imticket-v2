package org.example.ticket.testsupport;

import org.example.ticket.member.domain.Member;
import org.example.ticket.performance.domain.PerformanceTime;
import org.example.ticket.seat.domain.Seat;

/** 통합 테스트에서 예약을 만들 때 공통으로 쓰는 회원·회차·좌석 묶음이다. */
public record ReservationFixture(Member member, PerformanceTime performanceTime, Seat seat) {
}
