package org.example.ticket.notification.contact;

import org.springframework.data.jpa.repository.JpaRepository;

// 역할: 회원별 알림 연락처 aggregate를 조회하고 저장한다.
public interface MemberContactRepository extends JpaRepository<MemberContact, Long> {
}
