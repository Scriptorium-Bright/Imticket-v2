package org.example.ticket.reservation.repository;

import org.example.ticket.reservation.domain.ReservedSeat;
import org.example.ticket.seat.dto.SeatResponse;
import org.springframework.data.jpa.repository.*;
import org.springframework.data.repository.query.Param;

import java.util.List;

/** 예약과 좌석의 연결을 조회해 예매 상세, 결제 반영, 만료 좌석 반환에 제공한다. */
public interface ReservedSeatRepository extends JpaRepository<ReservedSeat, Long> {
    /** 여러 예약의 좌석 ID를 정렬 조회해 결제 확정 시 좌석 row를 잠글 입력으로 쓴다. */
    @Query("select rs.seat.id from ReservedSeat rs where rs.reservation.id in :reservationIds order by rs.seat.id")
    List<Long> findSeatIdsByReservationIds(@Param("reservationIds") List<Long> reservationIds);

    /** 만료 배치에서 각 좌석을 원래 예약에 묶기 위한 projection을 반환한다. */
    @Query("""
            select rs.reservation.id as reservationId, rs.seat.id as seatId from ReservedSeat rs
            where rs.reservation.id in :reservationIds order by rs.seat.id
            """)
    List<SeatLink> findSeatLinks(List<Long> reservationIds);

    /** 만료 batch의 예약과 잠금 대상 좌석 ID를 반환하는 projection 계약이다. */
    interface SeatLink {
        /** 좌석 연결이 속한 예약 ID다. */
        Long getReservationId();

        /** 반환해야 할 좌석 row ID다. */
        Long getSeatId();
    }

    /** 한 예약의 좌석 표시 정보를 ID 순으로 읽어 상세 응답을 구성한다. */
    @Query("select new org.example.ticket.seat.dto.SeatResponse(s.id, s.section, s.rowNumber, s.seatNumber, s.grade, s.price, s.status) " +
            "from ReservedSeat rs join rs.seat s where rs.reservation.id = :reservationId order by s.id")
    List<SeatResponse> findSeatResponsesByReservationId(@Param("reservationId") Long reservationId);
}
