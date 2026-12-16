package org.example.ticket.seat.cache.metrics;

import io.micrometer.core.instrument.MeterRegistry;
import org.springframework.transaction.support.TransactionSynchronization;

import java.time.Instant;
import java.util.List;

/** Records a write-back batch only after its database transaction commits. */
final class SeatProjectionMetricSynchronization implements TransactionSynchronization {
    private final MeterRegistry registry;
    private final int jobCount;
    private final int candidateCount;
    private final int uniqueSeatCount;
    private final int updatedSeatCount;
    private final List<Instant> createdAt;

    SeatProjectionMetricSynchronization(MeterRegistry registry, int jobCount, int candidateCount,
                                        int uniqueSeatCount, int updatedSeatCount, List<Instant> createdAt) {
        this.registry = registry;
        this.jobCount = jobCount;
        this.candidateCount = candidateCount;
        this.uniqueSeatCount = uniqueSeatCount;
        this.updatedSeatCount = updatedSeatCount;
        this.createdAt = List.copyOf(createdAt);
    }

    @Override
    public void afterCommit() {
        SeatCacheMetrics.recordProjection(registry, jobCount, candidateCount, uniqueSeatCount,
                updatedSeatCount, createdAt);
    }
}
