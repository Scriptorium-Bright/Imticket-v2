package org.example.ticket.seat.cache;

import org.example.ticket.seat.constant.SeatCacheMode;
import org.example.ticket.seat.cache.metrics.SeatCacheMetrics;
import org.example.ticket.seat.cache.dto.VersionedSeatMapEntry;

import com.fasterxml.jackson.databind.ObjectMapper;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.example.ticket.seat.domain.Seat;
import org.example.ticket.seat.constant.SeatStatus;
import org.example.ticket.seat.dto.SeatResponse;
import org.example.ticket.seat.repository.SeatRepository;
import org.example.ticket.venue.constant.SeatGrade;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.data.redis.connection.lettuce.LettuceConnectionFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.time.Duration;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.ThreadLocalRandom;

import static java.util.concurrent.TimeUnit.SECONDS;
import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

@EnabledIfEnvironmentVariable(named = "SEAT_CACHE_TEST_REDIS_HOST", matches = ".+")
class SeatMapCacheRedisTest {

    @Test
    void write_through_does_not_overwrite_a_newer_version_or_change_the_api_id() {
        Long timeId = ThreadLocalRandom.current().nextLong(1, Long.MAX_VALUE);
        Long seatId = 9_007_199_254_740_993L;
        var repository = mock(SeatRepository.class);
        when(repository.findVersionedSeatMap(timeId)).thenReturn(List.of(
                new VersionedSeatMapEntry(seatId, "A", 1, 1, SeatGrade.R, 1000, SeatStatus.AVAILABLE, 0L)));
        var factory = new LettuceConnectionFactory(System.getenv("SEAT_CACHE_TEST_REDIS_HOST"), 6379);
        factory.afterPropertiesSet();
        factory.start();
        try {
            var redis = new StringRedisTemplate(factory);
            var metrics = new SimpleMeterRegistry();
            var cache = new SeatMapCache(repository, redis, new ObjectMapper(), new SeatCacheMetrics(metrics),
                    SeatCacheMode.WRITE_THROUGH, Duration.ofSeconds(10), mock(SeatWriteBack.class));
            assertThat(cache.findSeatMap(timeId).getFirst().status()).isEqualTo(SeatStatus.AVAILABLE);
            cache.seatsChangedAfterCommit(timeId, List.of(
                    Seat.builder().id(seatId).version(2L).status(SeatStatus.RESERVED).build()), false);
            cache.seatsChangedAfterCommit(timeId, List.of(
                    Seat.builder().id(seatId).version(1L).status(SeatStatus.LOCKED).build()), false);
            assertThat(cache.findSeatMap(timeId)).containsExactly(
                    new SeatResponse(seatId, "A", 1, 1, SeatGrade.R, 1000, SeatStatus.RESERVED));
            assertThat(metrics.get("seat.cache.operations").tag("outcome", "write_through_updated").counter().count())
                    .isEqualTo(1);
            assertThat(metrics.get("seat.cache.operations").tag("outcome", "write_through_superseded").counter().count())
                    .isEqualTo(1);
        } finally {
            factory.destroy();
        }
    }

    @Test
    void a_load_that_started_before_invalidation_does_not_refill_the_cache() throws Exception {
        Long timeId = ThreadLocalRandom.current().nextLong(1, Long.MAX_VALUE);
        var repository = mock(SeatRepository.class);
        var factory = new LettuceConnectionFactory(System.getenv("SEAT_CACHE_TEST_REDIS_HOST"), 6379);
        factory.afterPropertiesSet();
        factory.start();
        try (var threads = Executors.newVirtualThreadPerTaskExecutor()) {
            var redis = new StringRedisTemplate(factory);
            var metrics = new SimpleMeterRegistry();
            var writeBack = mock(SeatWriteBack.class);
            when(writeBack.display(org.mockito.ArgumentMatchers.anyList())).thenAnswer(call -> call.getArgument(0));
            var cache = new SeatMapCache(repository, redis, new ObjectMapper(), new SeatCacheMetrics(metrics),
                    SeatCacheMode.CACHE_ASIDE, Duration.ofSeconds(10), writeBack);
            var snapshotRead = new CountDownLatch(1);
            var resume = new CountDownLatch(1);
            var available = new SeatResponse(1L, "A", 1, 1, SeatGrade.R, 1000, SeatStatus.AVAILABLE);
            var reserved = new SeatResponse(1L, "A", 1, 1, SeatGrade.R, 1000, SeatStatus.RESERVED);
            when(repository.findSeatMap(timeId)).thenAnswer(call -> {
                snapshotRead.countDown();
                assertThat(resume.await(5, SECONDS)).isTrue();
                return List.of(available);
            }).thenReturn(List.of(reserved));

            var first = threads.submit(() -> cache.findSeatMap(timeId));
            try {
                assertThat(snapshotRead.await(5, SECONDS)).isTrue();
                TransactionSynchronizationManager.initSynchronization();
                try {
                    cache.invalidateAfterCommit(timeId);
                    assertThat(metrics.find("seat.cache.operations").tag("outcome", "invalidated").counter()).isNull();
                    TransactionSynchronizationManager.getSynchronizations().forEach(it -> it.afterCommit());
                } finally {
                    TransactionSynchronizationManager.clearSynchronization();
                }
            } finally {
                resume.countDown();
            }
            assertThat(first.get(5, SECONDS)).containsExactly(available);
            assertThat(cache.findSeatMap(timeId)).containsExactly(reserved);
            assertThat(metrics.get("seat.cache.operations").tag("outcome", "fill_rejected").counter().count())
                    .isEqualTo(1);
        } finally {
            factory.destroy();
        }
    }
}
