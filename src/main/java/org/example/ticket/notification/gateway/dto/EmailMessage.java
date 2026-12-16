package org.example.ticket.notification.gateway.dto;

// 역할: Email Gateway에 전달할 수신자, 제목, 본문과 논리 이벤트 ID를 담는다.
public record EmailMessage(String eventId, String recipient, String subject, String body) {
}
