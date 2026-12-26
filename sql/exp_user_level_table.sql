-- Customer-level Intention-to-Treat (ITT) table anchored on all 42,000 assigned users.
-- Includes post-launch (2026-09-28..2026-11-22) and pre-treatment baseline (2026-08-03..2026-09-27)
-- metrics with zero-order users retained and zero-filled.
WITH order_metrics AS (
    SELECT
        o.customer_id,
        o.is_post_launch,
        o.is_night,
        o.gmv,
        o.discount,
        o.refunded_gmv_abs,
        o.delivery_fee,
        o.promo_code,
        cs.gross_margin_on_goods * (o.gmv - o.discount)
            + o.delivery_fee
            - cr.rider_cost_per_order
            - cs.packaging_cost_per_order AS variable_cm_official_inr,
        cs.gross_margin_on_goods * (o.gmv - o.discount - o.refunded_gmv_abs)
            + o.delivery_fee
            - cr.rider_cost_per_order
            - cs.packaging_cost_per_order AS variable_cm_refund_adj_inr,
        CASE WHEN o.is_night THEN COALESCE(sn.allocated_cost_per_order_inr, 0.0) ELSE 0.0 END AS allocated_night_store_cost_inr
    FROM v_orders_delivered o
    INNER JOIN cost_rider_by_hour cr
        ON o.ist_hour = cr.hour
    CROSS JOIN cost_sheet cs
    LEFT JOIN store_night_spine sn
        ON o.store_id = sn.store_id
       AND o.order_date_ist = sn.night_date_ist
       AND o.is_night = TRUE
),
user_agg AS (
    SELECT
        customer_id,
        -- Post-launch night
        SUM(CASE WHEN is_post_launch AND is_night THEN 1 ELSE 0 END) AS post_night_orders,
        SUM(CASE WHEN is_post_launch AND is_night THEN gmv ELSE 0.0 END) AS post_night_gmv,
        SUM(CASE WHEN is_post_launch AND is_night THEN discount ELSE 0.0 END) AS post_night_discount,
        SUM(CASE WHEN is_post_launch AND is_night THEN delivery_fee ELSE 0.0 END) AS post_night_delivery_fee,
        SUM(CASE WHEN is_post_launch AND is_night THEN refunded_gmv_abs ELSE 0.0 END) AS post_night_refunded_gmv,
        SUM(CASE WHEN is_post_launch AND is_night THEN variable_cm_official_inr ELSE 0.0 END) AS post_night_var_cm_official,
        SUM(CASE WHEN is_post_launch AND is_night THEN variable_cm_refund_adj_inr ELSE 0.0 END) AS post_night_var_cm_refund_adj,
        SUM(CASE WHEN is_post_launch AND is_night THEN variable_cm_official_inr - allocated_night_store_cost_inr ELSE 0.0 END) AS post_night_full_cm_official,
        SUM(CASE WHEN is_post_launch AND is_night AND promo_code = 'NIGHT15' THEN 1 ELSE 0 END) AS post_night_promo_orders,
        -- Post-launch day (cannibalisation check)
        SUM(CASE WHEN is_post_launch AND NOT is_night THEN 1 ELSE 0 END) AS post_day_orders,
        SUM(CASE WHEN is_post_launch AND NOT is_night THEN gmv ELSE 0.0 END) AS post_day_gmv,
        SUM(CASE WHEN is_post_launch AND NOT is_night THEN variable_cm_official_inr ELSE 0.0 END) AS post_day_var_cm_official,
        -- Post-launch overall
        SUM(CASE WHEN is_post_launch THEN 1 ELSE 0 END) AS post_total_orders,
        SUM(CASE WHEN is_post_launch THEN gmv ELSE 0.0 END) AS post_total_gmv,
        SUM(CASE WHEN is_post_launch THEN variable_cm_official_inr ELSE 0.0 END) AS post_total_var_cm_official,
        SUM(CASE WHEN is_post_launch THEN variable_cm_refund_adj_inr ELSE 0.0 END) AS post_total_var_cm_refund_adj,
        -- Pre-treatment baseline (2026-08-03 .. 2026-09-27, day-only historical behaviour)
        SUM(CASE WHEN NOT is_post_launch THEN 1 ELSE 0 END) AS pre_orders,
        SUM(CASE WHEN NOT is_post_launch THEN gmv ELSE 0.0 END) AS pre_gmv,
        SUM(CASE WHEN NOT is_post_launch THEN discount ELSE 0.0 END) AS pre_discount,
        SUM(CASE WHEN NOT is_post_launch THEN variable_cm_official_inr ELSE 0.0 END) AS pre_var_cm_official
    FROM order_metrics
    GROUP BY customer_id
)
SELECT
    ea.customer_id,
    ea.experiment_group,
    ea.assigned_at,
    c.city,
    c.signup_date,
    COALESCE(u.post_night_orders, 0) AS post_night_orders,
    CASE WHEN COALESCE(u.post_night_orders, 0) >= 1 THEN 1 ELSE 0 END AS post_night_converted,
    COALESCE(u.post_night_gmv, 0.0) AS post_night_gmv,
    COALESCE(u.post_night_discount, 0.0) AS post_night_discount,
    COALESCE(u.post_night_delivery_fee, 0.0) AS post_night_delivery_fee,
    COALESCE(u.post_night_refunded_gmv, 0.0) AS post_night_refunded_gmv,
    COALESCE(u.post_night_var_cm_official, 0.0) AS post_night_var_cm_official,
    COALESCE(u.post_night_var_cm_refund_adj, 0.0) AS post_night_var_cm_refund_adj,
    COALESCE(u.post_night_full_cm_official, 0.0) AS post_night_full_cm_official,
    COALESCE(u.post_night_promo_orders, 0) AS post_night_promo_orders,
    COALESCE(u.post_day_orders, 0) AS post_day_orders,
    COALESCE(u.post_day_gmv, 0.0) AS post_day_gmv,
    COALESCE(u.post_day_var_cm_official, 0.0) AS post_day_var_cm_official,
    COALESCE(u.post_total_orders, 0) AS post_total_orders,
    CASE WHEN COALESCE(u.post_total_orders, 0) >= 1 THEN 1 ELSE 0 END AS post_total_converted,
    COALESCE(u.post_total_gmv, 0.0) AS post_total_gmv,
    COALESCE(u.post_total_var_cm_official, 0.0) AS post_total_var_cm_official,
    COALESCE(u.post_total_var_cm_refund_adj, 0.0) AS post_total_var_cm_refund_adj,
    COALESCE(u.pre_orders, 0) AS pre_orders,
    CASE WHEN COALESCE(u.pre_orders, 0) >= 1 THEN 1 ELSE 0 END AS pre_converted,
    COALESCE(u.pre_gmv, 0.0) AS pre_gmv,
    COALESCE(u.pre_discount, 0.0) AS pre_discount,
    COALESCE(u.pre_var_cm_official, 0.0) AS pre_var_cm_official
FROM experiment_assignment_clean ea
INNER JOIN customers_clean c
    ON ea.customer_id = c.customer_id
LEFT JOIN user_agg u
    ON ea.customer_id = u.customer_id
ORDER BY ea.customer_id;
