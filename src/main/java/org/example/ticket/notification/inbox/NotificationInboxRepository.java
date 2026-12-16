package org.example.ticket.notification.inbox;

import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;

import java.time.Instant;
import java.util.List;

// 역할: 회원 소유권, 커서 페이지, 읽지 않음 수와 중복 이벤트를 조회·갱신한다.
public interface NotificationInboxRepository extends JpaRepository<NotificationInbox, Long> {
    // 최신 ID부터 첫 알림함 페이지를 가져온다.
    List<NotificationInbox> findByMemberIdOrderByIdDesc(Long memberId, Pageable page);
    // exclusive cursor 아래의 이전 알림을 최신순으로 조회한다.
    List<NotificationInbox> findByMemberIdAndIdLessThanOrderByIdDesc(Long memberId, Long cursor, Pageable page);
    // 해당 회원의 미확인 알림 수를 계산한다.
    long countByMemberIdAndReadAtIsNull(Long memberId);
    // 읽음 요청 대상이 해당 회원 소유인지 검사한다.
    boolean existsByIdAndMemberId(Long id, Long memberId);
    // 동일 회원에 같은 논리 이벤트가 이미 적재됐는지 확인한다.
    boolean existsByMemberIdAndEventId(Long memberId, String eventId);

    @Query("select n.memberId from NotificationInbox n where n.eventId = :eventId and n.memberId in :memberIds")
    // 현재 fanout 페이지 안에서 event를 이미 받은 회원 ID를 모은다.
    List<Long> existingRecipients(String eventId, List<Long> memberIds);

    @Modifying
    @Query("""
            update NotificationInbox n set n.readAt = :readAt
            where n.id = :id and n.memberId = :memberId and n.readAt is null
            """)
    // 본인 소유이며 아직 읽지 않은 행의 읽은 시각만 원자적으로 기록한다.
    int markRead(Long id, Long memberId, Instant readAt);
}
