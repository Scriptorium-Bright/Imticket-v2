package org.example.ticket.reservation.metrics;

import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import org.springframework.transaction.support.TransactionSynchronization;

/** Stops a reservation timer after commit or rollback and records its outcome. */
final class ReservationMetricSynchronization implements TransactionSynchronization {
    private final MeterRegistry registry;
    private final Timer.Sample sample;
    private final String metricName;
    private final String outcomeTag;

    ReservationMetricSynchronization(MeterRegistry registry, Timer.Sample sample, String metricName, String outcomeTag) {
        this.registry = registry;
        this.sample = sample;
        this.metricName = metricName;
        this.outcomeTag = outcomeTag;
    }

    @Override
    public void afterCompletion(int status) {
        String outcome = switch (status) {
            case STATUS_COMMITTED -> "committed";
            case STATUS_ROLLED_BACK -> "rolled_back";
            default -> "unknown";
        };
        sample.stop(registry.timer(metricName, outcomeTag, outcome));
    }
}
