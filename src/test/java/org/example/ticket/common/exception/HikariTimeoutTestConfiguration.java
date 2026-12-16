package org.example.ticket.common.exception;

import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.jdbc.core.JdbcTemplate;

/** Registers the pool timeout probe only in the integration test context. */
@TestConfiguration(proxyBeanMethods = false)
class HikariTimeoutTestConfiguration {
    @Bean
    HikariTimeoutProbeController hikariTimeoutProbeController(JdbcTemplate jdbcTemplate) {
        return new HikariTimeoutProbeController(jdbcTemplate);
    }
}
