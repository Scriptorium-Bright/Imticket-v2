package org.example.ticket.seat.cache.dto;

import org.example.ticket.seat.domain.Seat;

import java.util.Map;

/** Seat의 커밋된 상태를 Redis write-through script에 전달한다. */
public record ChangedSeat(Seat seat, boolean nativeVersionIncrement) {
    public long version() {
        return seat.getVersion() + (nativeVersionIncrement ? 1 : 0);
    }

    public Map<String, String> redisFields() {
        return Map.of("id", seat.getId().toString(), "version", Long.toString(version()),
                "status", nativeVersionIncrement ? "LOCKED" : seat.getStatus().name());
    }
}
