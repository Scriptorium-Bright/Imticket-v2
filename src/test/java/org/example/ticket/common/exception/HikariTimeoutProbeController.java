package org.example.ticket.common.exception;

import org.example.ticket.common.response.ApiResponse;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

/** Holds a JDBC connection for a real Hikari acquisition timeout request. */
@RestController
class HikariTimeoutProbeController {
    private final JdbcTemplate jdbcTemplate;

    HikariTimeoutProbeController(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    @GetMapping("/__test/hikari-timeout")
    ApiResponse<Integer> acquireConnection() {
        return ApiResponse.success(jdbcTemplate.queryForObject("SELECT 1", Integer.class));
    }
}
