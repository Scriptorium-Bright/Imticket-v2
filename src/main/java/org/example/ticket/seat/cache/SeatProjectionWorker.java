package org.example.ticket.seat.cache;

import lombok.RequiredArgsConstructor;
import org.example.ticket.seat.cache.metrics.SeatCacheMetrics;
import org.example.ticket.seat.repository.SeatRepository;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
public class SeatProjectionWorker {
    private final SeatProjectionJobRepository jobs;
    private final SeatRepository seats;
    private final SeatWriteBack writeBack;
    private final SeatCacheMetrics metrics;

    // Inherit the configured database isolation. The worker locks its jobs and seats before reading the ledger.
    @Transactional
    public void drain(int limit) {
        var batch = jobs.findAllByOrderByIdAsc(PageRequest.of(0, limit));
        if (batch.isEmpty()) {
            return;
        }
        var updates = batch.stream().flatMap(job -> job.affectedSeatIds().stream()).toList();
        var ids = updates.stream().distinct().sorted().toList();
        var existing = seats.findByIdsForUpdate(ids).stream().map(seat -> seat.getId()).toList();
        var statusGroups = writeBack.groupByCommittedStatus(existing);
        int updated = statusGroups.entrySet().stream()
                .mapToInt(group -> seats.updateStatusProjection(group.getKey().name(), group.getValue())).sum();
        jobs.deleteAllInBatch(batch);
        var createdAt = batch.stream().map(SeatProjectionJob::getCreatedAt).toList();
        metrics.recordProjectionAfterCommit(batch.size(), updates.size(), ids.size(), updated, createdAt);
    }
}
