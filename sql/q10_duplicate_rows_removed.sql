-- Q10: How many duplicate order rows did you remove?
-- Decision 4: headline count = 3,702 total duplicate extra raw rows removed
-- (dedup after city standardization and IST conversion); 3,685 non-test shown as audit detail.
SELECT
    COUNT(*) AS duplicate_rows_removed_total,
    SUM(CASE WHEN NOT is_test THEN 1 ELSE 0 END) AS duplicate_rows_removed_non_test,
    SUM(CASE WHEN is_test THEN 1 ELSE 0 END) AS duplicate_rows_removed_test,
    SUM(CASE WHEN status = 'DELIVERED' THEN 1 ELSE 0 END) AS removed_delivered,
    SUM(CASE WHEN status = 'REFUNDED' THEN 1 ELSE 0 END) AS removed_refunded,
    SUM(CASE WHEN status = 'CANCELLED' THEN 1 ELSE 0 END) AS removed_cancelled
FROM orders_duplicates_removed;
