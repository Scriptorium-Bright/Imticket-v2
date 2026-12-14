package org.example.ticket.notification.config;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.core.Binding;
import org.springframework.amqp.core.BindingBuilder;
import org.springframework.amqp.core.Declarables;
import org.springframework.amqp.core.DirectExchange;
import org.springframework.amqp.core.Queue;
import org.springframework.amqp.core.QueueBuilder;
import org.springframework.amqp.core.TopicExchange;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.amqp.support.converter.Jackson2JsonMessageConverter;
import org.springframework.amqp.support.converter.MessageConverter;
import org.springframework.boot.autoconfigure.amqp.RabbitTemplateCustomizer;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import java.util.List;
import java.util.Map;

@Configuration
@ConditionalOnProperty(name = "notification.enabled", havingValue = "true", matchIfMissing = true)
// 역할: 알림 exchange·queue·binding과 메시지 변환 및 publisher return 관측을 구성한다.
public class NotificationRabbitConfig {
    private static final Logger log = LoggerFactory.getLogger(NotificationRabbitConfig.class);

    @Bean
    // 환경 설정을 읽어 durable exchange, 업무 queue, DLQ와 routing binding을 한 번에 선언한다.
    Declarables notificationTopology(
            org.springframework.core.env.Environment environment
    ) {
        String exchangeName = environment.getRequiredProperty("notification.exchange");
        String queueName = environment.getRequiredProperty("notification.queue");
        String routingKey = environment.getRequiredProperty("notification.routing-key");
        String deadLetterExchangeName = environment.getRequiredProperty("notification.dead-letter-exchange");
        String deadLetterQueueName = environment.getRequiredProperty("notification.dead-letter-queue");
        String deadLetterRoutingKey = environment.getRequiredProperty("notification.dead-letter-routing-key");

        TopicExchange exchange = new TopicExchange(exchangeName, true, false);
        Queue queue = QueueBuilder.durable(queueName)
                .withArguments(Map.of(
                        "x-dead-letter-exchange", deadLetterExchangeName,
                        "x-dead-letter-routing-key", deadLetterRoutingKey
                ))
                .build();
        Binding binding = BindingBuilder.bind(queue).to(exchange).with(routingKey);

        DirectExchange deadLetterExchange = new DirectExchange(deadLetterExchangeName, true, false);
        Queue deadLetterQueue = QueueBuilder.durable(deadLetterQueueName).build();
        Binding deadLetterBinding = BindingBuilder.bind(deadLetterQueue)
                .to(deadLetterExchange)
                .with(deadLetterRoutingKey);
        String smsFailed = environment.getRequiredProperty("notification.sms.dead-letter-routing-key");
        Queue sms = channelQueue(environment.getRequiredProperty("notification.sms.queue"), deadLetterExchangeName, smsFailed);
        Queue smsDead = QueueBuilder.durable(environment.getRequiredProperty("notification.sms.dead-letter-queue")).build();
        String inboxFailed = environment.getRequiredProperty("notification.in-app.dead-letter-routing-key");
        Queue inbox = channelQueue(environment.getRequiredProperty("notification.in-app.queue"), deadLetterExchangeName, inboxFailed);
        Queue inboxDead = QueueBuilder.durable(environment.getRequiredProperty("notification.in-app.dead-letter-queue")).build();
        String inboxRoutingKey = environment.getRequiredProperty("notification.in-app.routing-key");
        String bulkQueueName = environment.getRequiredProperty("notification.email.bulk.queue");
        String bulkRoutingKey = environment.getRequiredProperty("notification.email.bulk.routing-key");
        if (List.of(queue, deadLetterQueue, sms, smsDead, inbox, inboxDead).stream()
                .anyMatch(candidate -> candidate.getName().equals(bulkQueueName))
                || bulkRoutingKey.equals(routingKey) || bulkRoutingKey.equals(inboxRoutingKey)
                || List.of(routingKey, inboxRoutingKey, bulkRoutingKey).stream()
                        .anyMatch(key -> key.isBlank() || key.contains("*") || key.contains("#"))) {
            throw new IllegalArgumentException("Bulk email requires a separate queue and exact routing keys");
        }
        Queue bulk = channelQueue(bulkQueueName, deadLetterExchangeName, deadLetterRoutingKey);
        return new Declarables(exchange, queue, binding, deadLetterExchange, deadLetterQueue, deadLetterBinding,
                bulk, BindingBuilder.bind(bulk).to(exchange).with(bulkRoutingKey),
                sms, BindingBuilder.bind(sms).to(exchange).with(routingKey),
                smsDead, BindingBuilder.bind(smsDead).to(deadLetterExchange).with(smsFailed),
                inbox, BindingBuilder.bind(inbox).to(exchange).with(routingKey),
                BindingBuilder.bind(inbox).to(exchange).with(inboxRoutingKey),
                inboxDead, BindingBuilder.bind(inboxDead).to(deadLetterExchange).with(inboxFailed));
    }

    // 채널 queue에 실패 메시지를 지정한 DLX/routing key로 넘기도록 구성한다.
    private Queue channelQueue(String name, String deadLetterExchange, String deadLetterKey) {
        return QueueBuilder.durable(name)
                .deadLetterExchange(deadLetterExchange)
                .deadLetterRoutingKey(deadLetterKey)
                .build();
    }

    @Bean
    // AMQP payload를 Java Time 타입이 포함된 JSON으로 직렬화한다.
    MessageConverter notificationMessageConverter() {
        ObjectMapper objectMapper = new ObjectMapper().registerModule(new JavaTimeModule());
        return new Jackson2JsonMessageConverter(objectMapper);
    }

    @Bean
    // unroutable Return을 계측하고 event ID와 broker 응답 정보를 오류 로그에 남긴다.
    RabbitTemplateCustomizer notificationRabbitTemplateCustomizer(MeterRegistry meterRegistry) {
        return (RabbitTemplate rabbitTemplate) -> rabbitTemplate.setReturnsCallback(returned -> {
            Counter.builder("notification.publisher.returned")
                    .register(meterRegistry)
                    .increment();
            Object eventId = returned.getMessage().getMessageProperties().getHeaders().get("eventId");
            log.error("Notification event returned by RabbitMQ: eventId={}, replyCode={}, replyText={}, routingKey={}",
                    eventId, returned.getReplyCode(), returned.getReplyText(), returned.getRoutingKey());
        });
    }

}
