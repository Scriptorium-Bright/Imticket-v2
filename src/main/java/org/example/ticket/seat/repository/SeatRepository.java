package org.example.ticket.seat.repository;

import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.Modifying;
import org.example.ticket.seat.domain.Seat;
import org.example.ticket.seat.domain.SeatStatus;
import org.example.ticket.seat.dto.SeatResponse;
import org.springframework.data.jpa.repository.*;
import org.springframework.data.repository.query.Param;

import java.util.List;

/** 좌석 상태 조회와 ID 순 비관적 잠금을 제공해 같은 좌석의 중복 선점을 막는다. */
public interface SeatRepository extends JpaRepository<Seat, Long> {
    /** 지정 회차에서 입력 좌석 중 특정 상태인 ID가 존재하는지 확인한다. */
    boolean existsByPerformanceTimeIdAndIdInAndStatus(Long performanceTimeId, List<Long> ids, SeatStatus status);

    /** 예약 생성 전에 회차 소속 좌석들을 ID 순으로 잠가 충돌 시 잠금 순서를 맞춘다. */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select s from Seat s where s.performanceTime.id = :performanceTimeId and s.id in :seatIds order by s.id")
    List<Seat> findByPerformanceTimeIdAndIdsForUpdate(@Param("performanceTimeId") Long performanceTimeId,
                                                       @Param("seatIds") List<Long> seatIds);

    /** 결제 완료·만료 처리에서 여러 예약 좌석을 ID 순으로 잠근다. */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select s from Seat s where s.id in :seatIds order by s.id")
    List<Seat> findByIdsForUpdate(@Param("seatIds") List<Long> seatIds);

    /** 이미 잠근 좌석 중 AVAILABLE 상태인 행만 조건부 일괄 선점한다. */
    @Modifying
    @Query(value = "update seat set seat_status = 'LOCKED', version = version + 1 " +
            "where performance_time_id = :performanceTimeId and id in (:seatIds) " +
            "and seat_status = 'AVAILABLE'", nativeQuery = true)
    int lockAvailableSeats(@Param("performanceTimeId") Long performanceTimeId,
                           @Param("seatIds") List<Long> seatIds);

    /** 한 회차 전체 좌석을 상태와 함께 읽어 좌석 지도 응답에 사용한다. */
    @Query("select new org.example.ticket.seat.dto.SeatResponse(s.id, s.section, s.rowNumber, s.seatNumber, s.grade, s.price, s.status) " +
            "from Seat s where s.performanceTime.id = :performanceTimeId order by s.id")
    List<SeatResponse> findSeatMap(@Param("performanceTimeId") Long performanceTimeId);

    /** 선택된 ID가 해당 회차에 속하는 좌석만 조회해 선택 요청을 검증한다. */
    @Query("select new org.example.ticket.seat.dto.SeatResponse(s.id, s.section, s.rowNumber, s.seatNumber, s.grade, s.price, s.status) " +
            "from Seat s where s.performanceTime.id = :performanceTimeId and s.id in :seatIds order by s.id")
    List<SeatResponse> findSeatSelection(@Param("performanceTimeId") Long performanceTimeId,
                                         @Param("seatIds") List<Long> seatIds);
}
