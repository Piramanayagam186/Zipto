-- Q9: What is the refund rate (refunded GMV as % of GMV) for night and day since launch?
-- Refunds inherit their parent order's IST date and night/day classification (Decision 5).
SELECT
    period_bucket,
    COUNT(*) AS delivered_orders,
    SUM(CASE WHEN has_refund THEN 1 ELSE 0 END) AS refunded_orders,
    ROUND(SUM(gmv), 2) AS gross_gmv_inr,
    ROUND(SUM(refunded_gmv_abs), 2) AS refunded_gmv_inr,
    ROUND(100.0 * SUM(refunded_gmv_abs) / SUM(gmv), 4) AS refund_gmv_rate_pct,
    ROUND(
        100.0 * CAST(SUM(CASE WHEN has_refund THEN 1 ELSE 0 END) AS DOUBLE) / COUNT(*),
        4
    ) AS refund_order_rate_pct
FROM v_orders_post_launch_delivered
GROUP BY period_bucket
ORDER BY CASE period_bucket WHEN 'night' THEN 1 ELSE 2 END;
