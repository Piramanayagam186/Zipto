-- Q6: What is the contribution margin per order for night and day orders since launch?
-- Official headline formula (Decision 2 — literal cost_sheet.json):
--   Net merchandise contribution = gross_margin_on_goods * (gmv - discount)
--   Net revenue contribution     = net merchandise contribution + delivery_fee
--   Contribution margin          = net revenue contribution - rider_cost - packaging_cost - allocated_night_store_cost
-- Refunds are excluded from the official Q6/Q7 headline formula (reported separately as sensitivity).
-- Night store fixed cost is aggregated directly from store_night_spine (896 records = 16 stores x 56 nights),
-- ensuring zero-order store-nights retain their fixed cost.
WITH order_economics AS (
    SELECT
        o.period_bucket,
        COUNT(*) AS delivered_orders,
        SUM(o.gmv) AS gross_gmv_inr,
        SUM(o.discount) AS discount_inr,
        SUM(cs.gross_margin_on_goods * (o.gmv - o.discount)) AS net_merch_contrib_inr,
        SUM(o.delivery_fee) AS delivery_fee_inr,
        SUM(cs.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee) AS net_revenue_contrib_inr,
        SUM(cr.rider_cost_per_order) AS rider_cost_inr,
        SUM(cs.packaging_cost_per_order) AS packaging_cost_inr,
        SUM(
            cs.gross_margin_on_goods * (o.gmv - o.discount)
            + o.delivery_fee
            - cr.rider_cost_per_order
            - cs.packaging_cost_per_order
        ) AS variable_cm_inr
    FROM v_orders_post_launch_delivered o
    INNER JOIN cost_rider_by_hour cr
        ON o.ist_hour = cr.hour
    CROSS JOIN cost_sheet cs
    GROUP BY o.period_bucket
),
fixed_night_cost AS (
    SELECT
        'night' AS period_bucket,
        SUM(fixed_night_cost_inr) AS night_store_cost_inr,
        COUNT(*) AS store_night_records
    FROM store_night_spine
)
SELECT
    oe.period_bucket,
    oe.delivered_orders,
    ROUND(oe.net_merch_contrib_inr / oe.delivered_orders, 2) AS net_merch_contrib_per_order_inr,
    ROUND(oe.delivery_fee_inr / oe.delivered_orders, 2) AS delivery_fee_per_order_inr,
    ROUND(oe.net_revenue_contrib_inr / oe.delivered_orders, 2) AS net_revenue_contrib_per_order_inr,
    ROUND(oe.rider_cost_inr / oe.delivered_orders, 2) AS rider_cost_per_order_inr,
    ROUND(oe.packaging_cost_inr / oe.delivered_orders, 2) AS packaging_cost_per_order_inr,
    ROUND(COALESCE(fc.night_store_cost_inr, 0.0) / oe.delivered_orders, 2) AS night_store_cost_per_order_inr,
    ROUND(COALESCE(fc.night_store_cost_inr, 0.0), 2) AS total_night_store_cost_inr,
    COALESCE(fc.store_night_records, 0) AS store_night_records,
    ROUND(oe.variable_cm_inr - COALESCE(fc.night_store_cost_inr, 0.0), 2) AS total_cm_official_inr,
    ROUND((oe.variable_cm_inr - COALESCE(fc.night_store_cost_inr, 0.0)) / oe.delivered_orders, 2) AS cm_official_per_order_inr
FROM order_economics oe
LEFT JOIN fixed_night_cost fc
    ON oe.period_bucket = fc.period_bucket
ORDER BY CASE oe.period_bucket WHEN 'night' THEN 1 ELSE 2 END;
