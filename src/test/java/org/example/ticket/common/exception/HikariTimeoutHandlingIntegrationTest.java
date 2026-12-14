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
// 역할: 커넥션 획득 timeout을 503으로 매핑하고 연결 회수 후 복구하는지 확인한다.
class HikariTimeoutHandlingIntegrationTest {

    @Autowired private DataSource dataSource;
    @Autowired private MockMvc mockMvc;

    @Test
    // Pool 고갈 때 timeout이 503으로 매핑되고 연결 반환 뒤 회복하는지 확인한다.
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
    // 테스트에서만 Pool 획득 실패 endpoint를 등록한다.
    static class ProbeConfiguration {
        @Bean
        // 실제 Spring MVC 요청으로 DataSource connection acquisition을 제한 시간 동안 기다리게 한다.
        HikariTimeoutProbeController hikariTimeoutProbeController(JdbcTemplate jdbcTemplate) {
            return new HikariTimeoutProbeController(jdbcTemplate);
        }
    }

    @RestController
    // 한 요청 동안 JDBC connection을 보유해 실제 Hikari 획득 timeout을 재현한다.
    static class HikariTimeoutProbeController {
        private final JdbcTemplate jdbcTemplate;

        // 테스트 요청에 필요한 JDBC query adapter를 주입받는다.
        HikariTimeoutProbeController(JdbcTemplate jdbcTemplate) {
            this.jdbcTemplate = jdbcTemplate;
        }

        @GetMapping("/__test/hikari-timeout")
        // DB connection이 반환된 뒤 작은 query를 실행해 복구 응답을 확인한다.
        ApiResponse<Integer> acquireConnection() {
            return ApiResponse.success(jdbcTemplate.queryForObject("SELECT 1", Integer.class));
        }
    }
}
