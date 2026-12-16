package org.example.ticket.seat.cache;

import org.example.ticket.seat.constant.SeatCacheMode;

import org.example.ticket.seat.cache.metrics.SeatCacheMetrics;
import org.example.ticket.seat.domain.Seat;
import org.example.ticket.seat.constant.SeatStatus;
import org.example.ticket.seat.dto.SeatResponse;
import org.example.ticket.seat.repository.SeatRepository;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DataAccessException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.RedisScript;
import org.springframework.stereotype.Service;

import java.time.Instant;
import java.util.ArrayList;
import java.util.EnumMap;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** Separates the committed booking ledger from the Redis and MySQL display projections. */
@Service
public class SeatWriteBack {
    private static final RedisScript<Long> STAGE = RedisScript.of("""
            local clock = redis.call('TIME')
            local now = clock[1] * 1000 + math.floor(clock[2] / 1000)
            local expiry = string.format('%.0f', now + 2000)
            for i = 2, #ARGV do
                redis.call('HSET', KEYS[1], ARGV[i], ARGV[1] .. ':' .. expiry)
            end
            redis.call('PEXPIRE', KEYS[1], 2000)
            return #ARGV - 1
            """, Long.class);
    private static final RedisScript<List> CURRENT_INTENTS = RedisScript.of("""
            local clock = redis.call('TIME')
            local now = clock[1] * 1000 + math.floor(clock[2] / 1000)
            local values = redis.call('HGETALL', KEYS[1])
            local current = {}
            for i = 1, #values, 2 do
                local status, expires = string.match(values[i + 1], '^([^:]+):(%d+)$')
                if expires and tonumber(expires) > now then
                    table.insert(current, values[i])
                    table.insert(current, status)
                end
            end
            return current
            """, List.class);

    private final SeatRepository seats;
    private final SeatProjectionJobRepository jobs;
    private final StringRedisTemplate redis;
    private final SeatCacheMetrics metrics;
    private final SeatCacheMode mode;

    public SeatWriteBack(SeatRepository seats, SeatProjectionJobRepository jobs, StringRedisTemplate redis,
                         SeatCacheMetrics metrics, @Value("${seat-cache.mode:OFF}") SeatCacheMode mode) {
        this.seats = seats;
        this.jobs = jobs;
        this.redis = redis;
        this.metrics = metrics;
        this.mode = mode;
    }

    public boolean enabled() {
        return mode == SeatCacheMode.WRITE_BACK || mode == SeatCacheMode.COALESCING;
    }

    boolean coalescing() {
        return mode == SeatCacheMode.COALESCING;
    }

    public boolean allAvailable(List<Seat> lockedSeats) {
        if (!enabled()) {
            return lockedSeats.stream().allMatch(seat -> seat.getStatus() == SeatStatus.AVAILABLE);
        }
        // ReservationCreationService locks these seat rows before this first consistent ledger read.
        return ledgerStates(lockedSeats.stream().map(Seat::getId).toList()).isEmpty();
    }

    public List<Seat> heldSeats(List<Seat> lockedSeats) {
        if (!enabled()) {
            return lockedSeats.stream().filter(seat -> seat.getStatus() == SeatStatus.LOCKED).toList();
        }
        var live = ledgerStates(lockedSeats.stream().map(Seat::getId).toList());
        return lockedSeats.stream().filter(seat -> live.get(seat.getId()) == SeatStatus.LOCKED).toList();
    }

    public List<SeatResponse> display(List<SeatResponse> physicalRows) {
        if (!enabled() || physicalRows.isEmpty()) {
            return physicalRows;
        }
        var live = ledgerStates(physicalRows.stream().map(SeatResponse::id).toList());
        return physicalRows.stream().map(row -> withStatus(row, live.getOrDefault(row.id(), SeatStatus.AVAILABLE))).toList();
    }

    /** Short-lived intentions affect only the public map; they never grant a reservation. */
    List<SeatResponse> showIntents(Long performanceTimeId, List<SeatResponse> rows) {
        if (!enabled() || rows.isEmpty()) {
            return rows;
        }
        try {
            var raw = redis.execute(CURRENT_INTENTS, List.of(intentKey(performanceTimeId)));
            if (raw == null || raw.isEmpty()) {
                return rows;
            }
            var overlay = new HashMap<Long, SeatStatus>();
            for (int i = 0; i < raw.size(); i += 2) {
                overlay.put(Long.valueOf(raw.get(i).toString()), SeatStatus.valueOf(raw.get(i + 1).toString()));
            }
            return rows.stream().map(row -> withStatus(row, overlay.getOrDefault(row.id(), row.status()))).toList();
        } catch (DataAccessException unavailable) {
            return rows;
        }
    }

    public boolean anyAvailable(Long timeId, List<Long> ids) {
        if (!enabled()) {
            return seats.existsByPerformanceTimeIdAndIdInAndStatus(timeId, ids, SeatStatus.AVAILABLE);
        }
        return display(seats.findSeatSelection(timeId, ids)).stream()
                .anyMatch(seat -> seat.status() == SeatStatus.AVAILABLE);
    }

    /** Registers a Redis intent before the synchronous ledger transaction finishes. */
    public void enqueue(Long timeId, List<Seat> affectedSeats, SeatStatus status) {
        if (!enabled() || affectedSeats.isEmpty()) {
            return;
        }
        var ids = affectedSeats.stream().map(Seat::getId).toList();
        var arguments = new Object[ids.size() + 1];
        arguments[0] = status.name();
        for (int i = 0; i < ids.size(); i++) {
            arguments[i + 1] = ids.get(i).toString();
        }
        try {
            redis.execute(STAGE, List.of(intentKey(timeId)), arguments);
            metrics.writeBackRedis("staged");
        } catch (DataAccessException unavailable) {
            metrics.writeBackRedis("fallback");
        }
        jobs.save(new SeatProjectionJob(ids, Instant.now()));
    }

    Map<SeatStatus, List<Long>> groupByCommittedStatus(List<Long> ids) {
        // SeatProjectionWorker locks the jobs and seat rows before this first consistent ledger read.
        var live = ledgerStates(ids);
        var grouped = new EnumMap<SeatStatus, List<Long>>(SeatStatus.class);
        for (Long id : ids) {
            grouped.computeIfAbsent(live.getOrDefault(id, SeatStatus.AVAILABLE), key -> new ArrayList<>()).add(id);
        }
        return grouped;
    }

    private Map<Long, SeatStatus> ledgerStates(List<Long> ids) {
        var result = new HashMap<Long, SeatStatus>();
        if (!ids.isEmpty()) {
            for (var row : seats.findLedgerStatuses(ids)) {
                if (row.getActiveCount() != 1) {
                    throw new IllegalStateException("Conflicting committed seat assignments for seat " + row.getSeatId());
                }
                result.put(row.getSeatId(), row.getStateRank() == 2 ? SeatStatus.RESERVED : SeatStatus.LOCKED);
            }
        }
        return result;
    }

    private SeatResponse withStatus(SeatResponse row, SeatStatus status) {
        return new SeatResponse(row.id(), row.section(), row.rowNumber(), row.seatNumber(), row.grade(), row.price(), status);
    }

    private String intentKey(Long timeId) {
        return "imticket:seat-write-back:{" + timeId + "}:intents";
    }
}
