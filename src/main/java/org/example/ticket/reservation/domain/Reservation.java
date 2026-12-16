package org.example.ticket.reservation.domain;

import org.example.ticket.reservation.constant.ReservationStatus;

import jakarta.persistence.*;
import lombok.*;
import org.example.ticket.member.domain.Member;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;

/** 좌석을 일정 시간 점유하고 결제 확정·만료로 생애주기가 바뀌는 예약 Aggregate다. */
@Entity
@Table(name = "reservation",
        indexes = @Index(name = "idx_reservation_status_expired_at", columnList = "reservation_status, expired_at"))
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class Reservation {
    @Id @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    @Column(name = "reservation_code", nullable = false, unique = true, length = 36)
    private String reservationCode;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "member_id", nullable = false)
    private Member member;
    @Column(name = "total_price", nullable = false)
    private Integer totalPrice;
    @Enumerated(EnumType.STRING)
    @Column(name = "reservation_status", nullable = false, length = 30)
    private ReservationStatus status;
    @Column(name = "expired_at")
    private LocalDateTime expiredAt;
    @Builder.Default
    @OneToMany(mappedBy = "reservation", cascade = CascadeType.ALL, orphanRemoval = true)
    private List<ReservedSeat> reservedSeats = new ArrayList<>();

    /** 신규 예약에 연결할 좌석 목록을 복사해 영속성 컬렉션 참조의 외부 변경을 막는다. */
    public void setReservedSeats(List<ReservedSeat> seats) { this.reservedSeats = new ArrayList<>(seats); }

    /** 결제가 반영된 예약을 확정하고 더는 유효하지 않은 결제 기한을 제거한다. */
    public void confirm() { status = ReservationStatus.CONFIRMED; expiredAt = null; }

    /** 결제 기한을 넘긴 예약을 만료로 전이한다. 좌석 반환은 전이 서비스가 함께 수행한다. */
    public void expire() { status = ReservationStatus.EXPIRED; }
}
