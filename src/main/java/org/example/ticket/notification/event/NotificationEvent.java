package org.example.ticket.notification.event;

import java.time.Instant;

public interface NotificationEvent {
    String eventId();
    String eventType();
    int eventVersion();
    Instant occurredAt();
}
