package org.example.ticket.performance.repository;
import jakarta.persistence.LockModeType;
import org.example.ticket.performance.domain.PerformanceTime;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;

import java.util.Optional;

public interface PerformanceTimeRepository extends JpaRepository<PerformanceTime, Long> {
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select p from PerformanceTime p where p.id = :id")
    Optional<PerformanceTime> lockById(Long id);
}
