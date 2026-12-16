package org.example.ticket.common.exception;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.ActiveProfiles;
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
@Import(HikariTimeoutTestConfiguration.class)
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

}
