package org.example.ticket.notification.testsupport;

/** RabbitMQ queue와 consumer 누적 지표 한 시점의 표본이다. */
public record QueueMetricSnapshot(long ready, long unacked, long dlqReady,
                                  long acknowledged, long receivedConfirm) {
}
