-- Q7: Which city has the most negative contribution margin per night order?
-- Fixed night store costs are aggregated directly from store_night_spine by city so
-- zero-order store-nights retain their INR 2,300 fixed cost.
WITH city_orders AS (
    SELECT
        o.city_clean AS city,
        COUNT(*) AS delivered_night_orders,
        SUM(cs.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee) AS net_revenue_contrib_inr,
        SUM(cr.rider_cost_per_order) AS rider_cost_inr,
        SUM(cs.packaging_cost_per_order) AS packaging_cost_inr,
        SUM(
            cs.gross_margin_on_goods * (o.gmv - o.discount)
            + o.delivery_fee
            - cr.rider_cost_per_order
            - cs.packaging_cost_per_order
        ) AS variable_cm_inr
    FROM v_orders_post_launch_night_delivered o
    INNER JOIN cost_rider_by_hour cr
        ON o.ist_hour = cr.hour
    CROSS JOIN cost_sheet cs
    GROUP BY o.city_clean
),
city_fixed AS (
    SELECT
        city,
        COUNT(*) AS store_night_records,
        SUM(fixed_night_cost_inr) AS fixed_night_cost_inr,
        SUM(CASE WHEN is_zero_order_night THEN 1 ELSE 0 END) AS zero_order_nights
    FROM store_night_spine
    GROUP BY city
)
SELECT
    RANK() OVER (
        ORDER BY (COALESCE(co.variable_cm_inr, 0.0) - cf.fixed_night_cost_inr)
                 / NULLIF(COALESCE(co.delivered_night_orders, 0), 0) ASC
    ) AS worst_margin_rank,
    cf.city,
    COALESCE(co.delivered_night_orders, 0) AS delivered_night_orders,
    cf.store_night_records,
    cf.zero_order_nights,
    ROUND(COALESCE(co.variable_cm_inr, 0.0) / NULLIF(co.delivered_night_orders, 0), 2) AS variable_cm_per_order_inr,
    ROUND(cf.fixed_night_cost_inr / NULLIF(co.delivered_night_orders, 0), 2) AS night_store_cost_per_order_inr,
    ROUND(cf.fixed_night_cost_inr, 2) AS total_fixed_night_cost_inr,
    ROUND(COALESCE(co.variable_cm_inr, 0.0) - cf.fixed_night_cost_inr, 2) AS total_cm_official_inr,
    ROUND(
        (COALESCE(co.variable_cm_inr, 0.0) - cf.fixed_night_cost_inr)
        / NULLIF(co.delivered_night_orders, 0),
        2
    ) AS cm_official_per_order_inr
FROM city_fixed cf
LEFT JOIN city_orders co
    ON cf.city = co.city
ORDER BY worst_margin_rank;
