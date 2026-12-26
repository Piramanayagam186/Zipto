-- Q5: What is the on-time % (delivered within promised minutes) for night and day since launch?
-- Definition (Decision 5): delivered_minutes <= promised_minutes (never hardcode promised duration).
-- IMPORTANT: Night (15 min) and Day (10 min) on-time rates are evaluated against different service promises.
SELECT
    period_bucket,
    COUNT(*) AS delivered_orders,
    SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(
        100.0 * AVG(CASE WHEN delivered_minutes <= promised_minutes THEN 1.0 ELSE 0.0 END),
        4
    ) AS on_time_pct,
    MIN(promised_minutes) AS min_promised_minutes,
    MAX(promised_minutes) AS max_promised_minutes,
    ROUND(AVG(promised_minutes), 2) AS avg_promised_minutes,
    ROUND(AVG(delivered_minutes), 2) AS avg_delivered_minutes
FROM v_orders_post_launch_delivered
GROUP BY period_bucket
ORDER BY CASE period_bucket WHEN 'night' THEN 1 ELSE 2 END;
