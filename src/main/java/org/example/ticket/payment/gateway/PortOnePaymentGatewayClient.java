package org.example.ticket.payment.gateway;

import org.example.ticket.common.exception.BusinessException;
import org.example.ticket.payment.dto.*;
import org.springframework.http.HttpStatus;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

/** PortOne 결제 조회 API를 호출하고 서버 주문과 승인 결과를 대조한다. */
public class PortOnePaymentGatewayClient implements PaymentGatewayClient {
    private static final String PAID = "PAID";
    private final RestClient restClient;

    /** 설정 단계에서 조립한 인증·base URL 설정 REST client를 주입받는다. */
    public PortOnePaymentGatewayClient(RestClient restClient) {
        this.restClient = restClient;
    }

    /** 실제 결제 Provider 선택 결과를 반환한다. */
    @Override public String provider() { return "PORTONE"; }

    /** 현재 연동에서는 merchant order ID를 Provider 결제 조회 ID로 사용한다. */
    @Override
    public String providerPaymentId(PaymentAuthorization authorization) {
        return authorization.merchantOrderId();
    }

    /** 요청 금액을 신뢰하지 않고 Provider 응답의 상태·주문·금액·통화를 검증한다. */
    @Override
    public VerifiedPayment verify(PaymentAuthorization authorization, String providerPaymentId) {
        if (!authorization.merchantOrderId().equals(providerPaymentId)) {
            throw mismatch();
        }
        PortOnePayment payment = fetch(providerPaymentId);
        if (!PAID.equals(payment.status()) || payment.transactionId() == null || payment.paidAt() == null) {
            throw rejected();
        }
        if (!authorization.merchantOrderId().equals(payment.id())
                || payment.amount() == null
                || !authorization.amount().equals(payment.amount().total())
                || !authorization.currency().equals(payment.currency())) {
            throw mismatch();
        }
        return new VerifiedPayment(payment.transactionId(), payment.id(), payment.amount().total(),
                payment.currency(), payment.paidAt().toLocalDateTime());
    }

    /** PortOne 결제 단건 조회를 수행하고 외부 호출 실패를 공통 Provider 오류로 바꾼다. */
    private PortOnePayment fetch(String providerPaymentId) {
        try {
            PortOnePayment payment = restClient.get().uri("/payments/{paymentId}", providerPaymentId)
                    .retrieve().body(PortOnePayment.class);
            if (payment == null) throw rejected();
            return payment;
        } catch (BusinessException exception) {
            throw exception;
        } catch (RestClientException exception) {
            throw rejected();
        }
    }

    /** 주문과 Provider 응답의 데이터 불일치를 409로 표현한다. */
    private BusinessException mismatch() {
        return new BusinessException(HttpStatus.CONFLICT, "PAYMENT_DETAILS_MISMATCH",
                "결제 승인 정보가 주문과 일치하지 않습니다.");
    }

    /** Provider 응답을 확인할 수 없는 상황을 502 도메인 오류로 표현한다. */
    private BusinessException rejected() {
        return new BusinessException(HttpStatus.BAD_GATEWAY, "PAYMENT_PROVIDER_REJECTED",
                "결제사 승인 정보를 확인할 수 없습니다.");
    }
}
