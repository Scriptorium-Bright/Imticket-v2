package org.example.ticket.reservation.domain;

import jakarta.persistence.*;
import lombok.*;
import org.example.ticket.seat.domain.Seat;

/** 예약에 포함된 좌석 연결을 저장하며 예약별 같은 좌석 중복 연결을 DB 제약으로 막는다. */
@Entity
@Table(name = "reserved_seat",
        uniqueConstraints = @UniqueConstraint(name = "uk_reserved_seat_reservation_seat",
                columnNames = {"reservation_id", "seat_id"}))
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class ReservedSeat {
    @Id @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "reservation_id", nullable = false)
    private Reservation reservation;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "seat_id", nullable = false)
    private Seat seat;
}
