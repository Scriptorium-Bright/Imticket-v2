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
// 역할: 도메인 트랜잭션 안에서 알림 발행 의도를 Outbox 행으로 저장한다.
public class OutboxWriter {
    private final EntityManager entityManager;
    private final ObjectMapper mapper;

    @Value("${notification.enabled:true}")
    private boolean enabled;

    @Transactional(propagation = Propagation.MANDATORY)
    // 호출자의 결제 transaction에 확정 알림 의도를 원자적으로 추가한다.
    public void enqueue(ReservationConfirmedEvent event, Long paymentOrderId) {
        if (enabled) {
            entityManager.persist(NotificationOutbox.pending(event, paymentOrderId));
        }
    }

    @Transactional(propagation = Propagation.MANDATORY)
    // 호출자의 상태 변경 transaction 안에서 인앱 이벤트 payload를 직렬화해 저장한다.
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
