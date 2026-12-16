package org.example.ticket.seat.cache;

import lombok.RequiredArgsConstructor;
import org.example.ticket.seat.cache.metrics.SeatCacheMetrics;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Component
@RequiredArgsConstructor
class SeatProjectionScheduler {
    private final SeatWriteBack writeBack;
    private final SeatProjectionWorker worker;
    private final SeatCacheMetrics metrics;

    @Value("${seat-cache.write-back-batch-size:32}")
    private int batchSize;

    @Scheduled(fixedDelayString = "${seat-cache.write-back-poll-delay:250ms}")
    public void poll() {
        if (!writeBack.enabled()) {
            return;
        }
        try {
            metrics.recordProjectionBatch(() -> worker.drain(writeBack.coalescing() ? batchSize : 1));
        } catch (RuntimeException failure) {
            metrics.recordProjectionBatchFailure();
            throw failure;
        }
    }
}
