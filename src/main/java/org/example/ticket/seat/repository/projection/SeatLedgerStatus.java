package org.example.ticket.seat.repository.projection;

/** 예약 장부를 기준으로 계산한 좌석의 현재 상태 projection이다. */
public interface SeatLedgerStatus {
    Long getSeatId();
    Long getActiveCount();
    Integer getStateRank();
}
