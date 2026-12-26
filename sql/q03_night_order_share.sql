-- Q3: What share of orders since launch are night orders (%)?
-- Night = 00:00 through 03:59 IST; Day = all other hours.
SELECT
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    SUM(CASE WHEN NOT is_night THEN 1 ELSE 0 END) AS day_orders,
    COUNT(*) AS total_orders,
    ROUND(100.0 * CAST(SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS DOUBLE) / COUNT(*), 4) AS night_order_share_pct,
    ROUND(100.0 * CAST(SUM(CASE WHEN NOT is_night THEN 1 ELSE 0 END) AS DOUBLE) / COUNT(*), 4) AS day_order_share_pct
FROM v_orders_post_launch_delivered;
