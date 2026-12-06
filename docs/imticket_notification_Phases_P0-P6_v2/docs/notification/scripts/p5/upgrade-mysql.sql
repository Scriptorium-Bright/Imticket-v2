-- Apply to an existing P4 schema before enabling P5. New schemas use the entity definitions.
-- P5 reservation transitions may precede payment, and sale reminders have no reservation.
ALTER TABLE notification_outbox
    MODIFY COLUMN reservation_id BIGINT NULL,
    MODIFY COLUMN payment_order_id BIGINT NULL;
