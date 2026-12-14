package org.example.ticket.reservation.service;

import org.example.ticket.reservation.dto.ReservationRequest;
import org.springframework.stereotype.Component;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;

/** 좌석 순서가 달라도 동일한 예약 요청으로 비교할 수 있도록 canonical hash를 만든다. */
@Component
public class ReservationRequestHasher {
    /** 회차 ID와 정렬한 좌석 ID를 SHA-256으로 해시해 멱등 키의 본문 재사용을 검사한다. */
    public String hash(ReservationRequest request) {
        String canonical = request.performanceTimeId() + ":" + request.seatIds().stream()
                .sorted().map(String::valueOf).reduce((a, b) -> a + "," + b).orElse("");
        try {
            return HexFormat.of().formatHex(
                    MessageDigest.getInstance("SHA-256").digest(canonical.getBytes(StandardCharsets.UTF_8))
            );
        } catch (NoSuchAlgorithmException exception) {
            throw new IllegalStateException("SHA-256을 사용할 수 없습니다.", exception);
        }
    }
}
