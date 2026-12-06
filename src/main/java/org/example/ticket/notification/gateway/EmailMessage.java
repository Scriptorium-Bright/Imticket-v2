package org.example.ticket.notification.gateway;

public record EmailMessage(String eventId, String recipient, String subject, String body) {
}
