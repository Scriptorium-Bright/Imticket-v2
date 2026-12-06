package org.example.ticket.notification.inbox;

import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;

import java.time.Instant;
import java.util.List;

interface NotificationInboxRepository extends JpaRepository<NotificationInbox, Long> {
    List<NotificationInbox> findByMemberIdOrderByIdDesc(Long memberId, Pageable page);
    List<NotificationInbox> findByMemberIdAndIdLessThanOrderByIdDesc(Long memberId, Long cursor, Pageable page);
    long countByMemberIdAndReadAtIsNull(Long memberId);
    boolean existsByIdAndMemberId(Long id, Long memberId);
    boolean existsByMemberIdAndEventId(Long memberId, String eventId);

    @Query("select n.memberId from NotificationInbox n where n.eventId = :eventId and n.memberId in :memberIds")
    List<Long> existingRecipients(String eventId, List<Long> memberIds);

    @Modifying
    @Query("""
            update NotificationInbox n set n.readAt = :readAt
            where n.id = :id and n.memberId = :memberId and n.readAt is null
            """)
    int markRead(Long id, Long memberId, Instant readAt);
}
