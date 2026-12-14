package org.example.ticket.payment.gateway;

import org.example.ticket.payment.dto.*;
import java.time.LocalDateTime;

/** 로컬·통합 테스트에서 외부 결제망 없이 주문 입력을 승인 결과로 돌려준다. */
public class FakePaymentGatewayClient implements PaymentGatewayClient {
    /** Fake 구현임을 상태와 테스트 출력에서 식별하게 한다. */
    @Override public String provider() { return "FAKE"; }

    /** merchant order ID에서 반복 가능한 Fake 결제 식별자를 만든다. */
    @Override
    public String providerPaymentId(PaymentAuthorization authorization) {
        return "fake-" + authorization.merchantOrderId();
    }

    /** 주문 금액·통화를 그대로 넣은 검증 결과를 만들어 내부 반영 경로를 시험한다. */
    @Override
    public VerifiedPayment verify(PaymentAuthorization authorization, String providerPaymentId) {
        return new VerifiedPayment(
                providerPaymentId,
                authorization.merchantOrderId(),
                authorization.amount(),
                authorization.currency(),
                LocalDateTime.now()
        );
    }
}
