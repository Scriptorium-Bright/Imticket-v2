package org.example.ticket.payment.config;

import org.example.ticket.payment.gateway.*;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.util.StringUtils;
import org.springframework.web.client.RestClient;

/** 환경 설정에 따라 테스트용 Fake 또는 인증된 PortOne 결제 client 하나를 등록한다. */
@Configuration
@EnableConfigurationProperties(PortOneProperties.class)
public class PaymentGatewayConfiguration {

    /** 기본·test 환경에서 외부 결제망 없이 예매/결제 상태 흐름을 실행한다. */
    @Bean
    @ConditionalOnProperty(prefix = "payment.gateway", name = "provider", havingValue = "fake", matchIfMissing = true)
    PaymentGatewayClient fakePaymentGatewayClient() {
        return new FakePaymentGatewayClient();
    }

    /** PortOne 선택 시 secret 누락을 기동 오류로 처리하고 인증된 REST client를 만든다. */
    @Bean
    @ConditionalOnProperty(prefix = "payment.gateway", name = "provider", havingValue = "portone")
    PaymentGatewayClient portOnePaymentGatewayClient(RestClient.Builder builder, PortOneProperties properties) {
        if (!StringUtils.hasText(properties.getApiSecret())) {
            throw new IllegalStateException("PAYMENT_GATEWAY_PROVIDER=portone requires PORTONE_API_SECRET");
        }
        RestClient client = builder.baseUrl(properties.getApiBaseUrl())
                .defaultHeader("Authorization", "PortOne " + properties.getApiSecret())
                .build();
        return new PortOnePaymentGatewayClient(client);
    }
}
