-- Q12: Experiment — night orders per assigned user (free_delivery vs control) since launch and % lift.
-- Strict Intention-to-Treat (ITT): LEFT JOIN starts from all 42,000 assigned users,
-- retaining zero-order users in the denominator.
WITH user_night_orders AS (
    SELECT
        ea.customer_id,
        ea.experiment_group,
        COUNT(o.order_id) AS night_orders
    FROM experiment_assignment_clean ea
    LEFT JOIN v_orders_post_launch_night_delivered o
        ON ea.customer_id = o.customer_id
    GROUP BY ea.customer_id, ea.experiment_group
),
group_stats AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders) AS total_night_orders,
        AVG(CAST(night_orders AS DOUBLE)) AS night_orders_per_assigned_user,
        SUM(CASE WHEN night_orders >= 1 THEN 1 ELSE 0 END) AS converting_users
    FROM user_night_orders
    GROUP BY experiment_group
),
pivoted AS (
    SELECT
        MAX(CASE WHEN experiment_group = 'free_delivery' THEN assigned_users END) AS treat_users,
        MAX(CASE WHEN experiment_group = 'control' THEN assigned_users END) AS control_users,
        MAX(CASE WHEN experiment_group = 'free_delivery' THEN total_night_orders END) AS treat_orders,
        MAX(CASE WHEN experiment_group = 'control' THEN total_night_orders END) AS control_orders,
        MAX(CASE WHEN experiment_group = 'free_delivery' THEN night_orders_per_assigned_user END) AS treat_rate,
        MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_assigned_user END) AS control_rate
    FROM group_stats
)
SELECT
    treat_users AS free_delivery_assigned_users,
    treat_orders AS free_delivery_night_orders,
    ROUND(treat_rate, 6) AS free_delivery_orders_per_user,
    control_users AS control_assigned_users,
    control_orders AS control_night_orders,
    ROUND(control_rate, 6) AS control_orders_per_user,
    ROUND(treat_rate - control_rate, 6) AS abs_diff_orders_per_user,
    ROUND(100.0 * (treat_rate - control_rate) / control_rate, 4) AS lift_pct
FROM pivoted;
