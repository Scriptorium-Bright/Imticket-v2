package org.example.ticket.seat.domain;

import org.example.ticket.seat.constant.SeatStatus;

import jakarta.persistence.*;
import lombok.*;
import org.example.ticket.performance.domain.PerformanceTime;
import org.example.ticket.venue.constant.SeatGrade;

/** 회차별 좌석과 가격·재고 상태를 저장하며 상태 변경은 예약 생애주기에서만 수행한다. */
@Entity
@Table(name = "seat",
        indexes = @Index(name = "idx_seat_performance_status", columnList = "performance_time_id, seat_status"),
        uniqueConstraints = @UniqueConstraint(name = "uk_seat_performance_position",
                columnNames = {"performance_time_id", "seat_section", "seat_row", "seat_number"}))
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class Seat {
    @Id @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "performance_time_id", nullable = false)
    private PerformanceTime performanceTime;
    @Column(name = "seat_section", nullable = false, length = 20)
    private String section;
    @Column(name = "seat_row", nullable = false)
    private Integer rowNumber;
    @Column(name = "seat_number", nullable = false)
    private Integer seatNumber;
    @Enumerated(EnumType.STRING)
    @Column(name = "seat_grade", nullable = false, length = 10)
    private SeatGrade grade;
    @Column(nullable = false)
    private Integer price;
    @Enumerated(EnumType.STRING)
    @Column(name = "seat_status", nullable = false, length = 20)
    private SeatStatus status;
    @Version
    private Long version;

    /** 결제 대기 예약이 좌석을 선점한 상태로 전이한다. 호출자는 좌석 row를 먼저 잠가야 한다. */
    public void lock() { status = SeatStatus.LOCKED; }

    /** 결제 확인 후 선점 좌석을 판매 확정 상태로 전이한다. */
    public void reserve() { status = SeatStatus.RESERVED; }

    /** 예약 만료 시 선점 좌석을 다시 판매 가능한 상태로 돌린다. */
    public void release() { status = SeatStatus.AVAILABLE; }
}
