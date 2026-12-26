-- Q4: What is the average order value (gross GMV) of night and day orders since launch?
-- Definition (Decision 5): AOV = average gross GMV of delivered orders (before discounts and refunds).
SELECT
    period_bucket,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(gmv), 2) AS gross_gmv_inr,
    ROUND(AVG(gmv), 2) AS aov_gross_gmv_inr
FROM v_orders_post_launch_delivered
GROUP BY period_bucket
ORDER BY CASE period_bucket WHEN 'night' THEN 1 ELSE 2 END;
