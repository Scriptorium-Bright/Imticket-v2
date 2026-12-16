package org.example.ticket.reservation.metrics;

import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.util.function.Supplier;

/** Owns reservation creation timers and their transaction outcome tags. */
@Component
public class ReservationMetrics {
    private final MeterRegistry registry;

    public ReservationMetrics(MeterRegistry registry) {
        this.registry = registry;
    }

    public <T> T measurePhase(String phase, Supplier<T> operation) {
        return registry.timer("reservation.creation.phase", "phase", phase).record(operation);
    }

    public void recordCreationTransaction() {
        recordAfterTransaction("reservation.creation.transaction", "outcome");
    }

    public void recordSeatLockHold() {
        recordAfterTransaction("reservation.creation.seat_lock_hold", "outcome");
    }

    private void recordAfterTransaction(String metricName, String outcomeTag) {
        Timer.Sample sample = Timer.start(registry);
        if (!TransactionSynchronizationManager.isSynchronizationActive()) {
            sample.stop(registry.timer(metricName, outcomeTag, "unknown"));
            return;
        }
        TransactionSynchronizationManager.registerSynchronization(
                new ReservationMetricSynchronization(registry, sample, metricName, outcomeTag));
    }
}
