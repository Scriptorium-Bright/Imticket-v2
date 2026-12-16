SET TRANSACTION ISOLATION LEVEL REPEATABLE READ;
START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY;
SELECT JSON_OBJECT('catalog_matches', EXISTS (
 SELECT 1 FROM performance_time pt JOIN performance p ON p.id=pt.performance_id
 JOIN venue_hall h ON h.id=pt.venue_hall_id WHERE pt.id=1
 AND p.id=1 AND h.id=1 AND p.title='k6-20261216T080741.100369Z_musical-high_15746252' AND h.name='k6-20261216T080741.100369Z_musical-high_15746252'),
 'seats', COALESCE((SELECT JSON_ARRAYAGG(JSON_OBJECT('id', s.id, 'status', s.seat_status))
 FROM seat s WHERE s.performance_time_id=1), JSON_ARRAY()),
 'confirmed_assignments', COALESCE((SELECT JSON_ARRAYAGG(JSON_OBJECT(
 'seat_id', rs.seat_id, 'reservation_id', rs.reservation_id))
 FROM reserved_seat rs JOIN seat s ON s.id=rs.seat_id
 JOIN reservation r ON r.id=rs.reservation_id
 WHERE s.performance_time_id=1 AND r.reservation_status='CONFIRMED'), JSON_ARRAY()));
COMMIT;
SELECT 'K6_INVENTORY_OK';
