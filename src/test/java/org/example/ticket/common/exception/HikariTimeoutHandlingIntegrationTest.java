package org.example.ticket.common.exception;

import org.example.ticket.common.response.ApiResponse;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.test.web.servlet.MockMvc;

import javax.sql.DataSource;
import java.sql.Connection;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@ActiveProfiles("test")
@SpringBootTest(
        properties = {
                "spring.datasource.hikari.maximum-pool-size=1",
                "spring.datasource.hikari.minimum-idle=1",
                "spring.datasource.hikari.connection-timeout=250"
        }
)
@AutoConfigureMockMvc(addFilters = false)
@Import(HikariTimeoutHandlingIntegrationTest.ProbeConfiguration.class)
class HikariTimeoutHandlingIntegrationTest {

    @Autowired private DataSource dataSource;
    @Autowired private MockMvc mockMvc;

    @Test
    void pool_acquisition_timeout_returns_503_and_recovers_after_connection_is_released() throws Exception {
        try (Connection heldConnection = dataSource.getConnection()) {
            mockMvc.perform(get("/__test/hikari-timeout"))
                    .andExpect(status().isServiceUnavailable())
                    .andExpect(jsonPath("$.success").value(false))
                    .andExpect(jsonPath("$.errorCode").value("DATABASE_UNAVAILABLE"))
                    .andExpect(result -> org.assertj.core.api.Assertions.assertThat(
                            result.getResponse().getHeader("Retry-After")).isEqualTo("1"));
        }

        mockMvc.perform(get("/__test/hikari-timeout"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.success").value(true))
                .andExpect(jsonPath("$.data").value(1));
    }

    @TestConfiguration(proxyBeanMethods = false)
    static class ProbeConfiguration {
        @Bean
        HikariTimeoutProbeController hikariTimeoutProbeController(JdbcTemplate jdbcTemplate) {
            return new HikariTimeoutProbeController(jdbcTemplate);
        }
    }

    @RestController
    static class HikariTimeoutProbeController {
        private final JdbcTemplate jdbcTemplate;

        HikariTimeoutProbeController(JdbcTemplate jdbcTemplate) {
            this.jdbcTemplate = jdbcTemplate;
        }

        @GetMapping("/__test/hikari-timeout")
        ApiResponse<Integer> acquireConnection() {
            return ApiResponse.success(jdbcTemplate.queryForObject("SELECT 1", Integer.class));
        }
    }
}
