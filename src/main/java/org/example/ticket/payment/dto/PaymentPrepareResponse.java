package org.example.ticket.payment.dto;
import org.example.ticket.payment.domain.PaymentOrder;
/** Provider 결제창 시작에 필요한 주문 및 Provider 식별자를 반환한다. */
public record PaymentPrepareResponse(Long paymentOrderId, String merchantOrderId, Integer amount,
                                     String currency, String provider, String providerPaymentId) {
    /** 내부 주문 정보와 Provider 연결값을 클라이언트 계약으로 변환한다. */
    public static PaymentPrepareResponse of(PaymentOrder order, String provider, String providerPaymentId) {
        return new PaymentPrepareResponse(order.getId(), order.getMerchantOrderId(), order.getAmount(),
                order.getCurrency(), provider, providerPaymentId);
    }
}
