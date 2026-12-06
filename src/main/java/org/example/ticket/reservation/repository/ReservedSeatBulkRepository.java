package org.example.ticket.reservation.repository;

import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.stream.Collectors;
import java.util.stream.LongStream;

@Repository
@RequiredArgsConstructor
public class ReservedSeatBulkRepository {
    private final JdbcTemplate jdbcTemplate;

    public int insertAll(Long reservationId, List<Long> seatIds) {
        if (seatIds.isEmpty()) {
            return 0;
        }

        String values = LongStream.range(0, seatIds.size())
                .mapToObj(ignored -> "(?, ?)")
                .collect(Collectors.joining(", "));
        String sql = "insert into reserved_seat (reservation_id, seat_id) values " + values;
        Object[] parameters = new Object[seatIds.size() * 2];
        for (int i = 0; i < seatIds.size(); i++) {
            parameters[i * 2] = reservationId;
            parameters[i * 2 + 1] = seatIds.get(i);
        }
        return jdbcTemplate.update(sql, parameters);
    }
}
