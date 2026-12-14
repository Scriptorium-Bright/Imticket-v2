package org.example.ticket.payment.config;

import lombok.Getter;
import lombok.Setter;
import org.springframework.boot.context.properties.ConfigurationProperties;

/** PortOne API 연결 주소와 secret 설정을 바인딩한다. secret 값은 로그나 응답에 노출하지 않는다. */
@Getter
@Setter
@ConfigurationProperties(prefix = "portone")
public class PortOneProperties {
    private String apiSecret = "";
    private String apiBaseUrl = "https://api.portone.io";
}
