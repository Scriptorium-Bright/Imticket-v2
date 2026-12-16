package org.example.ticket.notification.gateway;

import org.example.ticket.notification.gateway.dto.EmailMessage;

import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.mail.SimpleMailMessage;
import org.springframework.mail.javamail.JavaMailSender;
import org.springframework.stereotype.Component;

@Component
@RequiredArgsConstructor
@ConditionalOnProperty(prefix = "notification.email", name = "gateway", havingValue = "smtp")
// 역할: SMTP server에 이메일을 제출하는 EmailGateway 구현이다.
public class SmtpEmailGateway implements EmailGateway {
    private final JavaMailSender mailSender;

    @Value("${notification.email.from}")
    private String from;

    @Override
    // JavaMailSender로 SMTP 서버에 제출한 뒤 제공자 message ID 미지원 값을 반환한다.
    public String send(EmailMessage message) {
        SimpleMailMessage mail = new SimpleMailMessage();
        mail.setFrom(from);
        mail.setTo(message.recipient());
        mail.setSubject(message.subject());
        mail.setText(message.body());
        mailSender.send(mail);
        return null;
    }
}
