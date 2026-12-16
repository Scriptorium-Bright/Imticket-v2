package org.example.ticket.testsupport;

import org.example.ticket.member.domain.Member;
import org.example.ticket.performance.domain.PerformanceTime;
import org.example.ticket.seat.domain.Seat;

import java.util.List;

/** 여러 좌석을 예약하는 통합 테스트 fixture다. */
public record BatchReservationFixture(Member member, PerformanceTime performanceTime, List<Seat> seats) {
}
