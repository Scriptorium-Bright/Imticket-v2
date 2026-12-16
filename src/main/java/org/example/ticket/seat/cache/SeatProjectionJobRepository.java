package org.example.ticket.seat.cache;

import jakarta.persistence.LockModeType;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;

import java.util.List;

public interface SeatProjectionJobRepository extends JpaRepository<SeatProjectionJob, Long> {
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    List<SeatProjectionJob> findAllByOrderByIdAsc(Pageable page);
}
