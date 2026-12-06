package org.example.ticket.seat.repository;

import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.Modifying;
import org.example.ticket.seat.domain.Seat;
import org.example.ticket.seat.domain.SeatStatus;
import org.example.ticket.seat.dto.SeatResponse;
import org.springframework.data.jpa.repository.*;
import org.springframework.data.repository.query.Param;

import java.util.List;

public interface SeatRepository extends JpaRepository<Seat, Long> {
    boolean existsByPerformanceTimeIdAndIdInAndStatus(Long performanceTimeId, List<Long> ids, SeatStatus status);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select s from Seat s where s.performanceTime.id = :performanceTimeId and s.id in :seatIds order by s.id")
    List<Seat> findByPerformanceTimeIdAndIdsForUpdate(@Param("performanceTimeId") Long performanceTimeId,
                                                       @Param("seatIds") List<Long> seatIds);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select s from Seat s where s.id in :seatIds order by s.id")
    List<Seat> findByIdsForUpdate(@Param("seatIds") List<Long> seatIds);

    @Modifying
    @Query(value = "update seat set seat_status = 'LOCKED', version = version + 1 " +
            "where performance_time_id = :performanceTimeId and id in (:seatIds) " +
            "and seat_status = 'AVAILABLE'", nativeQuery = true)
    int lockAvailableSeats(@Param("performanceTimeId") Long performanceTimeId,
                           @Param("seatIds") List<Long> seatIds);

    @Query("select new org.example.ticket.seat.dto.SeatResponse(s.id, s.section, s.rowNumber, s.seatNumber, s.grade, s.price, s.status) " +
            "from Seat s where s.performanceTime.id = :performanceTimeId order by s.id")
    List<SeatResponse> findSeatMap(@Param("performanceTimeId") Long performanceTimeId);

    @Query("select new org.example.ticket.seat.dto.SeatResponse(s.id, s.section, s.rowNumber, s.seatNumber, s.grade, s.price, s.status) " +
            "from Seat s where s.performanceTime.id = :performanceTimeId and s.id in :seatIds order by s.id")
    List<SeatResponse> findSeatSelection(@Param("performanceTimeId") Long performanceTimeId,
                                         @Param("seatIds") List<Long> seatIds);
}
