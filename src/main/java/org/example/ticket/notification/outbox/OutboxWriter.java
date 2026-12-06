package org.example.ticket.notification.outbox;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.persistence.EntityManager;
import lombok.RequiredArgsConstructor;
import org.example.ticket.notification.event.ReservationConfirmedEvent;
import org.example.ticket.notification.event.InAppEvent;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
public class OutboxWriter {
    private final EntityManager entityManager;
    private final ObjectMapper mapper;

    @Value("${notification.enabled:true}")
    private boolean enabled;

    @Transactional(propagation = Propagation.MANDATORY)
    public void enqueue(ReservationConfirmedEvent event, Long paymentOrderId) {
        if (enabled) {
            entityManager.persist(NotificationOutbox.pending(event, paymentOrderId));
        }
    }

    @Transactional(propagation = Propagation.MANDATORY)
    public void enqueue(InAppEvent event, Long paymentOrderId) {
        if (enabled) {
            try {
                entityManager.persist(NotificationOutbox.pending(event, paymentOrderId,
                        mapper.writeValueAsString(event)));
            } catch (JsonProcessingException failure) {
                throw new IllegalArgumentException("Cannot serialize in-app notification.", failure);
            }
        }
    }
}
