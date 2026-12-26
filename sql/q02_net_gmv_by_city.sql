-- Q2: What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.
-- Refunds are already attributed to their parent order's IST date, city, and launch window.
SELECT
    RANK() OVER (ORDER BY SUM(gmv + refund_amount_signed) DESC) AS city_rank,
    city_clean AS city,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(gmv), 2) AS gross_gmv_inr,
    ROUND(SUM(refunded_gmv_abs), 2) AS refunded_gmv_inr,
    ROUND(SUM(gmv + refund_amount_signed), 2) AS net_gmv_inr
FROM v_orders_post_launch_delivered
GROUP BY city_clean
ORDER BY city_rank;
