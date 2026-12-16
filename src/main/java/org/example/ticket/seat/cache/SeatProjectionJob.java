package org.example.ticket.seat.cache;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Lob;
import jakarta.persistence.Table;
import lombok.Getter;

import java.time.Instant;
import java.util.Arrays;
import java.util.List;
import java.util.stream.Collectors;

/** A committed seat projection job is recoverable even if Redis loses its staging data. */
@Entity
@Getter
@Table(name = "seat_projection_job")
public class SeatProjectionJob {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Lob
    @Column(nullable = false)
    private String seatIds;

    @Column(nullable = false)
    private Instant createdAt;

    protected SeatProjectionJob() {}

    SeatProjectionJob(List<Long> seatIds, Instant createdAt) {
        this.seatIds = seatIds.stream().map(String::valueOf).collect(Collectors.joining(","));
        this.createdAt = createdAt;
    }

    List<Long> affectedSeatIds() {
        return Arrays.stream(seatIds.split(",")).map(Long::valueOf).toList();
    }
}
