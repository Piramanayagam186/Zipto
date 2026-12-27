# Zippto Night Owl Intelligence — Official Q1–Q12 Answer Table

All queries executed read-only against `data/processed/night_owl.duckdb` (with Q11 reading raw `data/raw/orders.csv` via portable relative path).

| ID | Question | Answer | SQL File |
| :---: | :--- | :--- | :--- |
| **Q1** | How many delivered orders are there after cleaning (all 16 weeks)? | 316,981 delivered orders | `sql/q01_delivered_orders.sql` |
| **Q2** | What is the net GMV (GMV minus refunds) by city since launch? Rank the cities. | #1 Bengaluru: INR 32,123,771.74 \| #2 Mumbai: INR 29,164,027.49 \| #3 Gurugram: INR 17,017,372.66 \| #4 Hyderabad: INR 16,815,852.52 | `sql/q02_net_gmv_by_city.sql` |
| **Q3** | What share of orders since launch are night orders (%)? | 16.89% (29,343 of 173,726) | `sql/q03_night_order_share.sql` |
| **Q4** | What is the average order value (GMV) of night and day orders since launch? | night: INR 475.08 \| day: INR 575.30 | `sql/q04_aov_night_vs_day.sql` |
| **Q5** | What is the on-time % (delivered within promised minutes) for night and day since launch? | night: 80.31% (promised 15 min) \| day: 66.58% (promised 10 min) | `sql/q05_ontime_pct_night_vs_day.sql` |
| **Q6** | What is the contribution margin per order for night and day orders since launch? | night: INR -21.52/order \| day: INR 97.17/order | `sql/q06_contribution_margin_night_vs_day.sql` |
| **Q7** | Which city has the most negative contribution margin per night order? | Hyderabad (INR -52.14/night order) | `sql/q07_city_night_contribution_margin.sql` |
| **Q8** | What is the night repeat rate (% of night customers with >= 2 night orders since launch)? | 85.72% (7,687 of 8,968) | `sql/q08_night_repeat_rate.sql` |
| **Q9** | What is the refund rate (refunded GMV as % of GMV) for night and day since launch? | night: 2.72% \| day: 1.81% | `sql/q09_refund_rate_night_vs_day.sql` |
| **Q10** | How many duplicate order rows did you remove? | 3,702 total (3,685 non-test, 17 test) | `sql/q10_duplicate_rows_removed.sql` |
| **Q11** | How many raw rows have timestamps stamped in UTC? | 102,224 raw UTC rows (of 340,249) | `sql/q11_raw_utc_rows.sql` |
| **Q12** | Experiment: night orders per assigned user (free_delivery vs control) since launch and % lift. | free_delivery: 0.7467 \| control: 0.6501 \| lift: +14.86% | `sql/q12_experiment_night_orders_per_user.sql` |

## Exact SQL Queries & Full Outputs

### Q1: How many delivered orders are there after cleaning (all 16 weeks)?
- **Answer:** 316,981 delivered orders
- **Notes:** Deduplicated, non-test, status = DELIVERED across all 16 weeks (2026-08-03 to 2026-11-22 IST).
- **Source:** `sql/q01_delivered_orders.sql`

```sql
-- Q1: How many delivered orders are there after cleaning (all 16 weeks)?
-- Source: v_orders_delivered (deduplicated, non-test, status = 'DELIVERED').
SELECT
    COUNT(*) AS delivered_orders_all_16_weeks,
    MIN(order_date_ist) AS min_order_date_ist,
    MAX(order_date_ist) AS max_order_date_ist,
    COUNT(DISTINCT order_date_ist) AS operating_days
FROM v_orders_delivered;
```

### Q2: What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.
- **Answer:** #1 Bengaluru: INR 32,123,771.74 | #2 Mumbai: INR 29,164,027.49 | #3 Gurugram: INR 17,017,372.66 | #4 Hyderabad: INR 16,815,852.52
- **Notes:** Post-launch delivered orders; refunds attributed to parent order IST date and city.
- **Source:** `sql/q02_net_gmv_by_city.sql`

```sql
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
```

### Q3: What share of orders since launch are night orders (%)?
- **Answer:** 16.89% (29,343 of 173,726)
- **Notes:** Night = 00:00-03:59 IST; Day = all other hours; delivered orders on or after 2026-09-28 00:00 IST.
- **Source:** `sql/q03_night_order_share.sql`

```sql
-- Q3: What share of orders since launch are night orders (%)?
-- Night = 00:00 through 03:59 IST; Day = all other hours.
SELECT
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    SUM(CASE WHEN NOT is_night THEN 1 ELSE 0 END) AS day_orders,
    COUNT(*) AS total_orders,
    ROUND(100.0 * CAST(SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS DOUBLE) / COUNT(*), 4) AS night_order_share_pct,
    ROUND(100.0 * CAST(SUM(CASE WHEN NOT is_night THEN 1 ELSE 0 END) AS DOUBLE) / COUNT(*), 4) AS day_order_share_pct
FROM v_orders_post_launch_delivered;
```

### Q4: What is the average order value (GMV) of night and day orders since launch?
- **Answer:** night: INR 475.08 | day: INR 575.30
- **Notes:** Decision 5: AOV = average gross GMV of delivered orders (before discounts and refunds).
- **Source:** `sql/q04_aov_night_vs_day.sql`

```sql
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
```

### Q5: What is the on-time % (delivered within promised minutes) for night and day since launch?
- **Answer:** night: 80.31% (promised 15 min) | day: 66.58% (promised 10 min)
- **Notes:** Decision 5: delivered_minutes <= promised_minutes (never hardcodes promised duration). Note: night (15 min) and day (10 min) are evaluated against different service promises and should not be compared as if sharing the same SLA threshold.
- **Source:** `sql/q05_ontime_pct_night_vs_day.sql`

```sql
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
```

### Q6: What is the contribution margin per order for night and day orders since launch?
- **Answer:** night: INR -21.52/order | day: INR 97.17/order
- **Notes:** Decision 2 official formula: 0.22*(GMV - discount) + delivery_fee - rider_cost - packaging - fixed night store cost (896 store-nights). Refunds excluded from headline.
- **Source:** `sql/q06_contribution_margin_night_vs_day.sql`

```sql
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
```

### Q7: Which city has the most negative contribution margin per night order?
- **Answer:** Hyderabad (INR -52.14/night order)
- **Notes:** Official headline formula aggregated from store_night_spine by city; zero-order nights retain INR 2,300 cost.
- **Source:** `sql/q07_city_night_contribution_margin.sql`

```sql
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
```

### Q8: What is the night repeat rate (% of night customers with >= 2 night orders since launch)?
- **Answer:** 85.72% (7,687 of 8,968)
- **Notes:** Denominator = distinct customers with >= 1 delivered night order since launch.
- **Source:** `sql/q08_night_repeat_rate.sql`

```sql
-- Q8: Night repeat rate — of customers with >= 1 night order since launch, what % placed >= 2?
WITH customer_night_orders AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM v_orders_post_launch_night_delivered
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
    SUM(CASE WHEN night_orders = 1 THEN 1 ELSE 0 END) AS one_time_customers,
    ROUND(
        100.0 * CAST(SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS DOUBLE) / COUNT(*),
        4
    ) AS night_repeat_rate_pct,
    ROUND(AVG(CAST(night_orders AS DOUBLE)), 4) AS avg_night_orders_per_active_customer
FROM customer_night_orders;
```

### Q9: What is the refund rate (refunded GMV as % of GMV) for night and day since launch?
- **Answer:** night: 2.72% | day: 1.81%
- **Notes:** Refunds inherit parent order IST date and night/day classification (avoids 6-hour lag spillover).
- **Source:** `sql/q09_refund_rate_night_vs_day.sql`

```sql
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
```

### Q10: How many duplicate order rows did you remove?
- **Answer:** 3,702 total (3,685 non-test, 17 test)
- **Notes:** Decision 4: 3,702 total duplicate extra raw rows removed after normalization & equivalence check (3,685 non-test + 17 test).
- **Source:** `sql/q10_duplicate_rows_removed.sql`

```sql
-- Q10: How many duplicate order rows did you remove?
-- Decision 4: headline count = 3,702 total duplicate extra raw rows removed
-- (dedup after city standardization and IST conversion); 3,685 non-test shown as audit detail.
SELECT
    COUNT(*) AS duplicate_rows_removed_total,
    SUM(CASE WHEN NOT is_test THEN 1 ELSE 0 END) AS duplicate_rows_removed_non_test,
    SUM(CASE WHEN is_test THEN 1 ELSE 0 END) AS duplicate_rows_removed_test,
    SUM(CASE WHEN status = 'DELIVERED' THEN 1 ELSE 0 END) AS removed_delivered,
    SUM(CASE WHEN status = 'REFUNDED' THEN 1 ELSE 0 END) AS removed_refunded,
    SUM(CASE WHEN status = 'CANCELLED' THEN 1 ELSE 0 END) AS removed_cancelled
FROM orders_duplicates_removed;
```

### Q11: How many raw rows have timestamps stamped in UTC?
- **Answer:** 102,224 raw UTC rows (of 340,249)
- **Notes:** Count on raw orders.csv rows with UTC 'Z' suffix (1:1 match with source_system = 'legacy_pos').
- **Source:** `sql/q11_raw_utc_rows.sql`

```sql
-- Q11: How many raw rows have timestamps stamped in UTC?
-- Portable relative path (works directly from project root; src/analytics_sql.py
-- resolves the path dynamically from src/config.py with zero Windows-specific paths).
SELECT
    COUNT(*) AS total_raw_rows,
    SUM(CASE WHEN ends_with(created_at, 'Z') THEN 1 ELSE 0 END) AS raw_rows_stamped_utc,
    SUM(CASE WHEN source_system = 'legacy_pos' THEN 1 ELSE 0 END) AS raw_rows_legacy_pos,
    SUM(CASE WHEN NOT ends_with(created_at, 'Z') THEN 1 ELSE 0 END) AS raw_rows_naive_ist
FROM read_csv(
    'data/raw/orders.csv',
    header = true,
    types = {'created_at': 'VARCHAR', 'source_system': 'VARCHAR'}
);
```

### Q12: Experiment: night orders per assigned user (free_delivery vs control) since launch and % lift.
- **Answer:** free_delivery: 0.7467 | control: 0.6501 | lift: +14.86%
- **Notes:** Strict Intention-to-Treat (ITT) across all 42,000 assigned users including zero-order users.
- **Source:** `sql/q12_experiment_night_orders_per_user.sql`

```sql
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
```
