package org.example.ticket.seat.cache;

import org.example.ticket.seat.cache.dto.ChangedSeat;
import org.springframework.transaction.support.TransactionSynchronization;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.BiConsumer;
import java.util.function.Consumer;

/** Commit 뒤 좌석 지도를 invalidate 또는 write-through 할 변경을 모은다. */
final class PendingSeatCacheInvalidation implements TransactionSynchronization {
    private final Consumer<Long> invalidate;
    private final BiConsumer<Long, List<ChangedSeat>> writeThrough;
    private final Set<Long> performanceTimeIds = new LinkedHashSet<>();
    private final Map<Long, List<ChangedSeat>> changes = new LinkedHashMap<>();

    PendingSeatCacheInvalidation(Consumer<Long> invalidate,
                                 BiConsumer<Long, List<ChangedSeat>> writeThrough) {
        this.invalidate = invalidate;
        this.writeThrough = writeThrough;
    }

    void addInvalidation(Long performanceTimeId) {
        performanceTimeIds.add(performanceTimeId);
    }

    void addChanges(Long performanceTimeId, List<ChangedSeat> changedSeats) {
        changes.computeIfAbsent(performanceTimeId, id -> new ArrayList<>()).addAll(changedSeats);
    }

    @Override
    public void afterCommit() {
        performanceTimeIds.forEach(invalidate);
        changes.forEach(writeThrough);
    }
}
