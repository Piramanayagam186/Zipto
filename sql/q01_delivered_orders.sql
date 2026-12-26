-- Q1: How many delivered orders are there after cleaning (all 16 weeks)?
-- Source: v_orders_delivered (deduplicated, non-test, status = 'DELIVERED').
SELECT
    COUNT(*) AS delivered_orders_all_16_weeks,
    MIN(order_date_ist) AS min_order_date_ist,
    MAX(order_date_ist) AS max_order_date_ist,
    COUNT(DISTINCT order_date_ist) AS operating_days
FROM v_orders_delivered;
