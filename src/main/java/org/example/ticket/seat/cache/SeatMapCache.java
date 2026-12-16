package org.example.ticket.seat.cache;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JavaType;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.example.ticket.seat.constant.SeatCacheMode;
import org.example.ticket.seat.cache.dto.ChangedSeat;
import org.example.ticket.seat.cache.dto.VersionedSeatMapEntry;
import org.example.ticket.seat.cache.metrics.SeatCacheMetrics;
import org.example.ticket.seat.domain.Seat;
import org.example.ticket.seat.dto.SeatResponse;
import org.example.ticket.seat.repository.SeatRepository;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DataAccessException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.RedisScript;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.time.Duration;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import java.util.stream.IntStream;

/** Redis stores the seat map displayed to customers. Booking decisions use MySQL. */
@Service
public class SeatMapCache {
    private static final RedisScript<String> GET_OR_CREATE_GENERATION = RedisScript.of("""
            local current = redis.call('GET', KEYS[1])
            if current then return current end
            redis.call('PSETEX', KEYS[1], ARGV[2], ARGV[1])
            return ARGV[1]
            """, String.class);
    private static final RedisScript<Long> FILL_IF_CURRENT = RedisScript.of("""
            if redis.call('GET', KEYS[1]) ~= ARGV[1] then return 0 end
            redis.call('PSETEX', KEYS[2], ARGV[2], ARGV[3])
            return 1
            """, Long.class);
    private static final RedisScript<Long> INVALIDATE = RedisScript.of("""
            redis.call('PSETEX', KEYS[1], ARGV[2], ARGV[1])
            redis.call('DEL', KEYS[2])
            return 1
            """, Long.class);
    private static final RedisScript<Long> WRITE_THROUGH = RedisScript.of("""
            local function newer(a, b)
                return not b or #a > #b or (#a == #b and a > b)
            end
            local changes = cjson.decode(ARGV[3])
            local value = redis.call('GET', KEYS[2])
            local map = value and cjson.decode(value) or nil
            local accepted = {}
            for _, change in ipairs(changes) do
                local old = redis.call('HGET', KEYS[3], change.id)
                local seen = old and cjson.decode(old).version or nil
                if newer(change.version, seen) then accepted[change.id] = change end
            end
            if next(accepted) == nil then return 0 end
            if map then
                for _, entry in ipairs(map) do
                    local change = accepted[entry.id]
                    if change and newer(change.version, entry.version) then
                        entry.status = change.status
                        entry.version = change.version
                    end
                end
            end
            for id, change in pairs(accepted) do
                redis.call('HSET', KEYS[3], id, cjson.encode(change))
            end
            redis.call('PEXPIRE', KEYS[3], ARGV[2])
            redis.call('PSETEX', KEYS[1], ARGV[2], ARGV[1])
            if not map then return 2 end
            redis.call('SET', KEYS[2], cjson.encode(map), 'KEEPTTL')
            return 1
            """, Long.class);

    private final SeatRepository seats;
    private final StringRedisTemplate redis;
    private final ObjectMapper mapper;
    private final SeatCacheMetrics metrics;
    private final SeatWriteBack writeBack;
    private final SeatCacheMode mode;
    private final long ttlMillis;
    private final String generationTtl;
    private final JavaType responseType;
    private final JavaType versionedType;
    private final List<Object> missLocks = IntStream.range(0, 64).mapToObj(i -> new Object()).toList();

    public SeatMapCache(SeatRepository seats, StringRedisTemplate redis, ObjectMapper mapper, SeatCacheMetrics metrics,
                        @Value("${seat-cache.mode:OFF}") SeatCacheMode mode, @Value("${seat-cache.ttl:2s}") Duration ttl,
                        SeatWriteBack writeBack) {
        this.seats = seats;
        this.redis = redis;
        this.mapper = mapper;
        this.metrics = metrics;
        this.writeBack = writeBack;
        this.mode = mode;
        this.responseType = mapper.getTypeFactory().constructCollectionType(List.class, SeatResponse.class);
        this.versionedType = mapper.getTypeFactory().constructCollectionType(List.class, VersionedSeatMapEntry.class);
        this.ttlMillis = ttl.toMillis();
        if (ttlMillis < 1 || ttlMillis > 60_000) {
            throw new IllegalArgumentException("Seat map TTL must be between 1ms and 60s");
        }
        this.generationTtl = Long.toString(ttlMillis + 30_000);
    }

    public List<SeatResponse> findSeatMap(Long performanceTimeId) {
        var map = findCachedOrLoad(performanceTimeId);
        return writeBack.enabled() ? writeBack.showIntents(performanceTimeId, map) : map;
    }

    private List<SeatResponse> findCachedOrLoad(Long performanceTimeId) {
        if (mode == SeatCacheMode.OFF) {
            return loadDisplay(performanceTimeId);
        }
        List<String> keys = keys(performanceTimeId);
        try {
            var cached = get(keys.getLast());
            if (cached != null) {
                record("hit");
                return cached;
            }
        } catch (DataAccessException | JsonProcessingException unavailable) {
            record("read_fallback");
            return loadDisplay(performanceTimeId);
        }
        synchronized (missLocks.get(Math.floorMod(performanceTimeId.hashCode(), missLocks.size()))) {
            return loadOnMiss(performanceTimeId, keys);
        }
    }

    private List<SeatResponse> loadOnMiss(Long performanceTimeId, List<String> keys) {
        String generation;
        try {
            var cached = get(keys.getLast());
            if (cached != null) {
                record("hit");
                return cached;
            }
            generation = redis.execute(GET_OR_CREATE_GENERATION, List.of(keys.getFirst()),
                    UUID.randomUUID().toString(), generationTtl);
        } catch (DataAccessException | JsonProcessingException unavailable) {
            record("read_fallback");
            return loadDisplay(performanceTimeId);
        }

        record("miss");
        long started = System.nanoTime();
        List<?> projection;
        List<SeatResponse> current;
        if (mode == SeatCacheMode.WRITE_THROUGH) {
            var versioned = seats.findVersionedSeatMap(performanceTimeId);
            projection = versioned;
            current = versioned.stream().map(VersionedSeatMapEntry::response).toList();
        } else {
            current = loadDisplay(performanceTimeId);
            projection = current;
        }
        if (generation == null || current.isEmpty()) {
            return current;
        }
        try {
            String value = mapper.writeValueAsString(projection);
            long remaining = ttlMillis - TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started);
            if (remaining > 0) {
                Long result = redis.execute(FILL_IF_CURRENT, keys, generation, Long.toString(remaining), value);
                record(Long.valueOf(1).equals(result) ? "filled" : "fill_rejected");
            }
        } catch (DataAccessException | JsonProcessingException unavailable) {
            record("fill_failure");
        }
        return current;
    }

    public void invalidateAfterCommit(Long performanceTimeId) {
        if (mode == SeatCacheMode.OFF) {
            return;
        }
        if (!TransactionSynchronizationManager.isSynchronizationActive()) {
            invalidate(performanceTimeId);
            return;
        }
        pendingInvalidation().addInvalidation(performanceTimeId);
    }

    /** For bulk SQL the managed entity retains the version from before the native update. */
    public void seatsChangedAfterCommit(Long performanceTimeId, List<Seat> changedSeats, boolean nativeVersionIncrement) {
        if (mode != SeatCacheMode.WRITE_THROUGH) {
            invalidateAfterCommit(performanceTimeId);
            return;
        }
        if (changedSeats.isEmpty()) {
            return;
        }
        var changes = changedSeats.stream().map(seat -> new ChangedSeat(seat, nativeVersionIncrement)).toList();
        if (!TransactionSynchronizationManager.isSynchronizationActive()) {
            writeThrough(performanceTimeId, changes);
            return;
        }
        pendingInvalidation().addChanges(performanceTimeId, changes);
    }

    private PendingSeatCacheInvalidation pendingInvalidation() {
        for (var synchronization : TransactionSynchronizationManager.getSynchronizations()) {
            if (synchronization instanceof PendingSeatCacheInvalidation pending) {
                return pending;
            }
        }
        var pending = new PendingSeatCacheInvalidation(this::invalidate, this::writeThrough);
        TransactionSynchronizationManager.registerSynchronization(pending);
        return pending;
    }

    private void invalidate(Long performanceTimeId) {
        try {
            redis.execute(INVALIDATE, keys(performanceTimeId), UUID.randomUUID().toString(), generationTtl);
            record("invalidated");
        } catch (DataAccessException unavailable) {
            record("invalidate_failure");
        }
    }

    private List<SeatResponse> get(String key) throws JsonProcessingException {
        String value = redis.opsForValue().get(key);
        if (value == null) {
            return null;
        }
        if (mode == SeatCacheMode.WRITE_THROUGH) {
            List<VersionedSeatMapEntry> versioned = mapper.readValue(value, versionedType);
            return versioned.stream().map(VersionedSeatMapEntry::response).toList();
        }
        return mapper.readValue(value, responseType);
    }

    private void record(String outcome) {
        metrics.cacheOperation(outcome);
    }

    private List<SeatResponse> loadDisplay(Long performanceTimeId) {
        return writeBack.display(seats.findSeatMap(performanceTimeId));
    }

    private List<String> keys(Long performanceTimeId) {
        String variant = switch (mode) {
            case WRITE_THROUGH -> "v2";
            case WRITE_BACK -> "v3";
            case COALESCING -> "v4";
            default -> "v1";
        };
        String prefix = "imticket:seat-map:" + variant + ":{" + performanceTimeId + "}";
        return List.of(prefix + ":generation", prefix + ":data");
    }

    private void writeThrough(Long performanceTimeId, List<ChangedSeat> changedSeats) {
        var keys = new ArrayList<>(keys(performanceTimeId));
        keys.add(keys.getFirst() + ":changes");
        try {
            var latest = new LinkedHashMap<Long, ChangedSeat>();
            for (var change : changedSeats) {
                latest.merge(change.seat().getId(), change,
                        (a, b) -> a.version() > b.version() ? a : b);
            }
            var updates = latest.values().stream().map(ChangedSeat::redisFields).toList();
            Long result = redis.execute(WRITE_THROUGH, keys, UUID.randomUUID().toString(),
                    generationTtl, mapper.writeValueAsString(updates));
            record("write_through_" + (Long.valueOf(1).equals(result) ? "updated" :
                    Long.valueOf(2).equals(result) ? "cold" : "superseded"));
        } catch (DataAccessException | JsonProcessingException unavailable) {
            record("write_through_failure");
        }
    }

}
