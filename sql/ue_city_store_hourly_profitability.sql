-- Post-launch hourly unit economics (delivered orders joined to cost_sheet & cost_rider_by_hour).
-- Note: Fixed store-night cost (INR 2,300/shift) covers 00:00-03:59 IST as a whole.
-- Hourly rows report exact variable CM per order AND an order-weighted allocated fixed-cost view
-- (clearly separated so shift overhead is not mistaken for an hour-specific causal cost).
SELECT
    o.ist_hour,
    o.period_bucket,
    COUNT(*) AS delivered_orders,
    SUM(o.gmv) AS gross_gmv_inr,
    SUM(o.discount) AS discount_inr,
    SUM(o.refunded_gmv_abs) AS refunded_gmv_inr,
    SUM(o.delivery_fee) AS delivery_fee_inr,
    SUM(cr.rider_cost_per_order) AS rider_cost_inr,
    SUM(cs.packaging_cost_per_order) AS packaging_cost_inr,
    SUM(cs.gross_margin_on_goods * (o.gmv - o.discount)) AS net_merch_contrib_official_inr,
    SUM(cs.gross_margin_on_goods * (o.gmv - o.discount - o.refunded_gmv_abs)) AS net_merch_contrib_refund_adj_inr,
    SUM(
        cs.gross_margin_on_goods * (o.gmv - o.discount)
        + o.delivery_fee
        - cr.rider_cost_per_order
        - cs.packaging_cost_per_order
    ) AS variable_cm_official_inr,
    SUM(
        cs.gross_margin_on_goods * (o.gmv - o.discount - o.refunded_gmv_abs)
        + o.delivery_fee
        - cr.rider_cost_per_order
        - cs.packaging_cost_per_order
    ) AS variable_cm_refund_adj_inr,
    SUM(CASE WHEN o.is_night THEN COALESCE(sn.allocated_cost_per_order_inr, 0.0) ELSE 0.0 END) AS allocated_night_store_cost_inr
FROM v_orders_post_launch_delivered o
INNER JOIN cost_rider_by_hour cr
    ON o.ist_hour = cr.hour
CROSS JOIN cost_sheet cs
LEFT JOIN store_night_spine sn
    ON o.store_id = sn.store_id
   AND o.order_date_ist = sn.night_date_ist
   AND o.is_night = TRUE
GROUP BY o.ist_hour, o.period_bucket
ORDER BY o.ist_hour;
