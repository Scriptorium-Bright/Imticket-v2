package org.example.ticket.seat.constant;

/** 좌석 지도의 읽기·갱신 전략을 선택한다. */
public enum SeatCacheMode {
    OFF,
    CACHE_ASIDE,
    WRITE_THROUGH,
    WRITE_BACK,
    COALESCING
}
