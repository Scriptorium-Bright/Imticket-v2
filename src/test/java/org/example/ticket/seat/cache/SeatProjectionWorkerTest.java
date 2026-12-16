package org.example.ticket.seat.cache;

import org.example.ticket.seat.cache.metrics.SeatCacheMetrics;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.example.ticket.seat.domain.Seat;
import org.example.ticket.seat.constant.SeatStatus;
import org.example.ticket.seat.repository.SeatRepository;
import org.junit.jupiter.api.Test;
import org.springframework.data.domain.PageRequest;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.time.Instant;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class SeatProjectionWorkerTest {
    @Test
    void jobs_for_the_same_seat_are_coalesced_and_use_the_committed_status() {
        var jobs = mock(SeatProjectionJobRepository.class);
        var seats = mock(SeatRepository.class);
        var writeBack = mock(SeatWriteBack.class);
        var metrics = new SimpleMeterRegistry();
        var worker = new SeatProjectionWorker(jobs, seats, writeBack, new SeatCacheMetrics(metrics));
        var batch = List.of(new SeatProjectionJob(List.of(1L), Instant.now()),
                new SeatProjectionJob(List.of(1L), Instant.now()));
        when(jobs.findAllByOrderByIdAsc(PageRequest.of(0, 32))).thenReturn(batch);
        when(seats.findByIdsForUpdate(List.of(1L))).thenReturn(List.of(Seat.builder().id(1L).build()));
        when(writeBack.groupByCommittedStatus(List.of(1L))).thenReturn(Map.of(SeatStatus.RESERVED, List.of(1L)));
        when(seats.updateStatusProjection("RESERVED", List.of(1L))).thenReturn(1);

        TransactionSynchronizationManager.initSynchronization();
        try {
            worker.drain(32);
            verify(seats).updateStatusProjection("RESERVED", List.of(1L));
            verify(jobs).deleteAllInBatch(batch);
            TransactionSynchronizationManager.getSynchronizations().forEach(it -> it.afterCommit());
        } finally {
            TransactionSynchronizationManager.clearSynchronization();
        }
        assertThat(metrics.get("seat.write.back.seats.candidates").counter().count()).isEqualTo(2);
        assertThat(metrics.get("seat.write.back.seats.coalesced").counter().count()).isEqualTo(1);
        assertThat(metrics.get("seat.write.back.seats.updated").counter().count()).isEqualTo(1);
    }
}
