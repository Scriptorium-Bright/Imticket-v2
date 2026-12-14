package org.example.ticket.reservation.domain;
/** 예매 멱등 claim의 처리 중·성공·실패 상태를 나타낸다. */
public enum IdempotencyStatus { PROCESSING, SUCCEEDED, FAILED }
