package org.example.ticket.seat.cache.dto;

import com.fasterxml.jackson.databind.annotation.JsonSerialize;
import com.fasterxml.jackson.databind.ser.std.ToStringSerializer;
import org.example.ticket.seat.constant.SeatStatus;
import org.example.ticket.seat.dto.SeatResponse;
import org.example.ticket.venue.constant.SeatGrade;

/** The Redis projection includes a version for conditional updates. */
public record VersionedSeatMapEntry(
        @JsonSerialize(using = ToStringSerializer.class) Long id,
        String section, Integer rowNumber, Integer seatNumber, SeatGrade grade, Integer price, SeatStatus status,
        @JsonSerialize(using = ToStringSerializer.class) Long version) {

    public SeatResponse response() {
        return new SeatResponse(id, section, rowNumber, seatNumber, grade, price, status);
    }
}
