package org.example.ticket.notification;

import org.junit.jupiter.api.Test;
import org.springframework.amqp.core.Binding;
import org.springframework.amqp.core.Declarables;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;

import static org.assertj.core.api.Assertions.assertThat;

@SpringBootTest(properties = {
        "notification.enabled=true",
        "notification.outbox.relay-enabled=false",
        "spring.rabbitmq.listener.simple.auto-startup=false"
})
@ActiveProfiles("test")
class NotificationEmailRoutingTest {

    @Autowired
    private Declarables notificationTopology;

    @Test
    void bulkRoutingKeyReachesOnlyTheBulkEmailQueue() {
        var bindings = notificationTopology.getDeclarablesByType(Binding.class);

        assertThat(bindings.stream().filter(binding -> binding.getExchange().equals("notification.events"))
                .filter(binding -> binding.getRoutingKey().equals("notification.bulk"))
                .map(Binding::getDestination).toList())
                .containsExactly("notification.email.bulk");
        assertThat(bindings.stream().filter(binding -> binding.getExchange().equals("notification.events"))
                .filter(binding -> binding.getRoutingKey().equals("reservation.confirmed"))
                .map(Binding::getDestination).toList())
                .containsExactlyInAnyOrder("notification.email", "notification.email.sms", "notification.email.in-app");
    }
}
