package org.example.ticket.reservation.service;

import org.example.ticket.reservation.constant.ReservationStatus;

import lombok.RequiredArgsConstructor;
import org.example.ticket.reservation.domain.*;
import org.example.ticket.reservation.repository.*;
import org.example.ticket.reservation.repository.projection.SeatLinkProjection;
import org.example.ticket.seat.domain.Seat;
import org.example.ticket.seat.repository.SeatRepository;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.List;
import java.util.function.Function;
import java.util.stream.Collectors;

/** 결제 대기 시간이 지난 예약을 잠그고 만료 전이를 배치 적용한다. */
@Service
@RequiredArgsConstructor
public class ReservationExpirationService {
    private final ReservationRepository reservationRepository;
    private final ReservedSeatRepository reservedSeatRepository;
    private final SeatRepository seatRepository;
    private final ReservationExpiryTransition expiryTransition;

    // 후보 ID를 batch 조회한 뒤 예약과 좌석을 잠그고 만료 조건을 다시 확인해 전이한다.
    @Transactional
    public int expire(LocalDateTime now, int batchSize) {
        List<Long> ids = reservationRepository.findExpiredIds(
                ReservationStatus.PENDING_PAYMENT, now, PageRequest.of(0, batchSize));
        if (ids.isEmpty()) return 0;

        List<Reservation> reservations = reservationRepository.findByIdsForUpdate(ids);
        List<Reservation> expired = reservations.stream()
                .filter(r -> r.getStatus() == ReservationStatus.PENDING_PAYMENT)
                .filter(r -> r.getExpiredAt() != null && r.getExpiredAt().isBefore(now))
                .toList();
        if (expired.isEmpty()) return 0;

        List<Long> expiredIds = expired.stream().map(Reservation::getId).toList();
        var links = reservedSeatRepository.findSeatLinks(expiredIds);
        var seatIds = links.stream().map(SeatLinkProjection::getSeatId).distinct().toList();
        List<Seat> seats = seatIds.isEmpty() ? List.of() : seatRepository.findByIdsForUpdate(seatIds);
        var seatsById = seats.stream().collect(Collectors.toMap(Seat::getId, Function.identity()));
        var seatsByReservation = links.stream().collect(Collectors.groupingBy(
                SeatLinkProjection::getReservationId,
                Collectors.mapping(link -> seatsById.get(link.getSeatId()), Collectors.toList())));
        expired.forEach(reservation -> expiryTransition.expire(reservation,
                seatsByReservation.getOrDefault(reservation.getId(), List.of())));
        return expired.size();
    }
}
