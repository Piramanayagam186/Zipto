-- Store-night profitability table anchored on store_night_spine (896 records = 16 stores x 56 nights).
-- Preserves zero-order store-nights with their full INR 2,300 fixed cost.
-- Includes both OFFICIAL headline CM and separately labelled REFUND-ADJUSTED sensitivity CM.
WITH order_by_store_night AS (
    SELECT
        o.store_id,
        o.order_date_ist AS night_date_ist,
        COUNT(*) AS delivered_night_orders,
        SUM(o.gmv) AS gross_gmv_inr,
        SUM(o.discount) AS discount_inr,
        SUM(o.refunded_gmv_abs) AS refunded_gmv_inr,
        SUM(o.delivery_fee) AS delivery_fee_inr,
        SUM(cr.rider_cost_per_order) AS rider_cost_inr,
        SUM(cs.packaging_cost_per_order) AS packaging_cost_inr,
        SUM(cs.gross_margin_on_goods * (o.gmv - o.discount)) AS net_merch_contrib_official_inr,
        SUM(cs.gross_margin_on_goods * (o.gmv - o.discount - o.refunded_gmv_abs)) AS net_merch_contrib_refund_adj_inr,
        SUM(cs.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee) AS net_revenue_contrib_official_inr,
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
        ) AS variable_cm_refund_adj_inr
    FROM v_orders_post_launch_night_delivered o
    INNER JOIN cost_rider_by_hour cr
        ON o.ist_hour = cr.hour
    CROSS JOIN cost_sheet cs
    GROUP BY o.store_id, o.order_date_ist
)
SELECT
    s.store_id,
    s.city,
    s.night_date_ist,
    s.fixed_night_cost_inr,
    s.is_zero_order_night,
    COALESCE(o.delivered_night_orders, 0) AS delivered_night_orders,
    COALESCE(o.gross_gmv_inr, 0.0) AS gross_gmv_inr,
    COALESCE(o.discount_inr, 0.0) AS discount_inr,
    COALESCE(o.refunded_gmv_inr, 0.0) AS refunded_gmv_inr,
    COALESCE(o.delivery_fee_inr, 0.0) AS delivery_fee_inr,
    COALESCE(o.rider_cost_inr, 0.0) AS rider_cost_inr,
    COALESCE(o.packaging_cost_inr, 0.0) AS packaging_cost_inr,
    COALESCE(o.net_merch_contrib_official_inr, 0.0) AS net_merch_contrib_official_inr,
    COALESCE(o.net_merch_contrib_refund_adj_inr, 0.0) AS net_merch_contrib_refund_adj_inr,
    COALESCE(o.net_revenue_contrib_official_inr, 0.0) AS net_revenue_contrib_official_inr,
    COALESCE(o.variable_cm_official_inr, 0.0) AS variable_cm_official_inr,
    COALESCE(o.variable_cm_refund_adj_inr, 0.0) AS variable_cm_refund_adj_inr,
    COALESCE(o.variable_cm_official_inr, 0.0) - s.fixed_night_cost_inr AS total_cm_official_inr,
    COALESCE(o.variable_cm_refund_adj_inr, 0.0) - s.fixed_night_cost_inr AS total_cm_refund_adj_inr,
    s.allocated_cost_per_order_inr
FROM store_night_spine s
LEFT JOIN order_by_store_night o
    ON s.store_id = o.store_id
   AND s.night_date_ist = o.night_date_ist
ORDER BY s.night_date_ist, s.store_id;
