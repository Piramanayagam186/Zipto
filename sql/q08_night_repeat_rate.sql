-- Q8: Night repeat rate — of customers with >= 1 night order since launch, what % placed >= 2?
WITH customer_night_orders AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM v_orders_post_launch_night_delivered
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
    SUM(CASE WHEN night_orders = 1 THEN 1 ELSE 0 END) AS one_time_customers,
    ROUND(
        100.0 * CAST(SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS DOUBLE) / COUNT(*),
        4
    ) AS night_repeat_rate_pct,
    ROUND(AVG(CAST(night_orders AS DOUBLE)), 4) AS avg_night_orders_per_active_customer
FROM customer_night_orders;
