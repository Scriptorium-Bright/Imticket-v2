package org.example.ticket.payment.gateway;
import org.example.ticket.payment.dto.*;
/** 실제 결제 Provider와 Fake 구현이 공유하는 주문 준비·승인 확인 경계다. */
public interface PaymentGatewayClient {
    /** 실행 설정에 선택된 Provider의 식별자를 반환한다. */
    String provider();

    /** 결제창 요청에 사용할 Provider 측 주문 ID를 만든다. */
    String providerPaymentId(PaymentAuthorization authorization);

    /** Provider에 저장된 결제 사실을 조회해 내부 검증 값으로 변환한다. */
    VerifiedPayment verify(PaymentAuthorization authorization, String providerPaymentId);
}
