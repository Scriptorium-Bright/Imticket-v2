package org.example.ticket.payment.constant;
/** 주문의 승인 대기, 승인 후 내부 반영, 환불 요청·완료 생애주기를 표현한다. */
public enum PaymentOrderStatus { READY, PAID_UNAPPLIED, APPLIED, REFUND_PENDING, REFUNDED }
