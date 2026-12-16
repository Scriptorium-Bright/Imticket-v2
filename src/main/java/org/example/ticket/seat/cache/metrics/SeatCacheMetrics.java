package org.example.ticket.seat.cache.metrics;

import io.micrometer.core.instrument.MeterRegistry;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.time.Instant;
import java.util.List;

/** Owns cache and write-back projection measurements. */
@Component
public class SeatCacheMetrics {
    private final MeterRegistry registry;

    public SeatCacheMetrics(MeterRegistry registry) {
        this.registry = registry;
    }

    public void cacheOperation(String outcome) {
        registry.counter("seat.cache.operations", "outcome", outcome).increment();
    }

    public void writeBackRedis(String outcome) {
        registry.counter("seat.write.back.redis", "outcome", outcome).increment();
    }

    public void recordProjectionBatch(Runnable operation) {
        registry.timer("seat.write.back.batch").record(operation);
    }

    public void recordProjectionBatchFailure() {
        registry.counter("seat.write.back.batch.failures").increment();
    }

    public void recordProjectionAfterCommit(int jobCount, int candidateCount, int uniqueSeatCount,
                                            int updatedSeatCount, List<Instant> createdAt) {
        org.springframework.transaction.support.TransactionSynchronizationManager.registerSynchronization(
                new SeatProjectionMetricSynchronization(registry, jobCount, candidateCount, uniqueSeatCount,
                        updatedSeatCount, createdAt));
    }

    static void recordProjection(MeterRegistry registry, int jobCount, int candidateCount, int uniqueSeatCount,
                                 int updatedSeatCount, List<Instant> createdAt) {
        registry.counter("seat.write.back.jobs.completed").increment(jobCount);
        registry.counter("seat.write.back.seats.candidates").increment(candidateCount);
        registry.counter("seat.write.back.seats.coalesced").increment(candidateCount - uniqueSeatCount);
        registry.counter("seat.write.back.seats.updated").increment(updatedSeatCount);
        Instant now = Instant.now();
        createdAt.forEach(created -> registry.timer("seat.write.back.lag").record(Duration.between(created, now)));
    }
}
