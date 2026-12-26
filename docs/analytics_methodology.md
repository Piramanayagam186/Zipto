# Zippto Night Owl Intelligence — Phase 2 Analytics Methodology

This document records the exact, authoritative definitions, formulas, SQL lineage,
statistical methods, and known limitations used by the Phase 2 analytics engine.

## 1. Data Foundation & Guardrails

- **Database:** `data/processed/night_owl.duckdb` (always opened **`read_only=True`** in Phase 2).
- **Timestamp hygiene:** `orders_clean` retains the raw string `created_at` alongside the
  cleaned IST timestamp `created_at_ist` (`TIMESTAMP_NS`). Every analytical query uses
  `created_at_ist`, `order_date_ist` (`DATE`), `ist_hour`, `is_night`, and `is_post_launch` —
  never raw `created_at`.
- **Operating windows:**
  - **Pre-treatment period:** `2026-08-03` to `2026-09-27` IST (56 days, day-only hours `06:00–23:59`).
  - **Post-launch / experiment period:** `2026-09-28` to `2026-11-22` IST (56 days = 8 weeks).
  - **Night window:** `00:00:00` through `03:59:59 IST` (`ist_hour IN (0, 1, 2, 3)`). Everything else is **Day**.
  - **Refund-tail exclusion:** The 36 trailing refunds stamped on `2026-11-23` belong to `2026-11-22`
    parent orders (exact 6-hour lag) and are attributed back to their parent orders. `2026-11-23` is
    **excluded** from the operating store-night spine.
- **SQL portability:** All official SQL queries live in `sql/` with zero Windows-specific absolute
  paths. `sql/q11_raw_utc_rows.sql` references `'data/raw/orders.csv'`, resolved dynamically via
  `src/config.py` inside `src/analytics_sql.py`.

## 2. Official Q1–Q12 Query Registry

| ID | File | Core Definition |
| :---: | :--- | :--- |
| Q1 | `sql/q01_delivered_orders.sql` | Cleaned, deduplicated, non-test `DELIVERED` orders across all 16 weeks. |
| Q2 | `sql/q02_net_gmv_by_city.sql` | Post-launch `SUM(gmv) - SUM(refunded_gmv_abs)` by canonical city, ranked descending. |
| Q3 | `sql/q03_night_order_share.sql` | Night delivered orders ÷ total post-launch delivered orders (%). |
| Q4 | `sql/q04_aov_night_vs_day.sql` | Average gross `gmv` of delivered orders (before discounts & refunds), night vs. day. |
| Q5 | `sql/q05_ontime_pct_night_vs_day.sql` | `%` where `delivered_minutes <= promised_minutes` (night = 15 min, day = 10 min; never hardcoded). |
| Q6 | `sql/q06_contribution_margin_night_vs_day.sql` | Official `cost_sheet.json` CM/order with fixed night store cost from `store_night_spine` (896 records). |
| Q7 | `sql/q07_city_night_contribution_margin.sql` | City-level night CM/order ranked ascending (worst first), anchored on `store_night_spine`. |
| Q8 | `sql/q08_night_repeat_rate.sql` | `%` of distinct post-launch night customers with `>= 2` delivered night orders. |
| Q9 | `sql/q09_refund_rate_night_vs_day.sql` | Refunded GMV ÷ gross GMV (%) using **parent order** IST date & night/day bucket. |
| Q10 | `sql/q10_duplicate_rows_removed.sql` | Total duplicate extra raw rows removed (`3,702`: `3,685` non-test + `17` test). |
| Q11 | `sql/q11_raw_utc_rows.sql` | Raw `orders.csv` rows with UTC `'Z'` timestamps (`102,224`, 1:1 with `legacy_pos`). |
| Q12 | `sql/q12_experiment_night_orders_per_user.sql` | ITT night orders per assigned user (`free_delivery` vs. `control`) across all 42,000 users & `%` lift. |

## 3. Unit Economics & Consistent Break-Even Equations

Parameters loaded dynamically from DuckDB `cost_sheet` and `cost_rider_by_hour`:
- `m = 0.22` — merchandise gross margin on goods
- `A` — average gross GMV per delivered order (INR)
- `D` — **average flat discount amount per delivered order (INR)** *(single consistent discount definition across all formulas)*
- `L` — average delivery fee per delivered order (INR)
- `R` — average rider cost per delivered order (INR; ₹58 for `00:00–03:59`, ₹42 for `04:00–05:59` & `22:00–23:59`, ₹34 for `06:00–21:59` IST)
- `P = 7.0` — packaging cost per order (INR)
- `F = 2300.0` — fixed night store cost per night-enabled store-night (INR)
- `N` — delivered night orders per store-night (`store_night_spine`: 16 stores × 56 nights = 896 records)
- `G_r` — average refunded GMV per order (INR; **only** in the separately labelled refund-adjusted sensitivity view)

### Official Headline Formula (Decision 2)
```text
CM/order = m * (A - D) + L - R - P - F / N
```
Refunds are **excluded** from the official Q6/Q7 headline formula (reported separately in Q9).

### Refund-Adjusted Sensitivity Formula (Separately Labelled)
```text
CM_adj/order = m * (A - D - G_r) + L - R - P - F / N
```

### Consistent Break-Even Formulas (Flat Discount `D`)
```text
Break-even AOV:                     A* = D + (R + P + F/N - L) / m
Break-even delivery fee:            L* = R + P + F/N - m * (A - D)
Break-even rider cost:              R* = m * (A - D) + L - P - F/N
Break-even orders per store-night:  N* = F / (m * (A - D) + L - R - P)
```
For refund-adjusted sensitivity, replace `(A - D)` with `(A - D - G_r)` (adding `G_r` to `A*`).
When variable CM per order `<= 0`, `N*` is reported as **unreachable** (`null`).

### Zero-Order Store-Nights & Hourly Allocation Note
- Total fixed night store cost is always aggregated directly from `store_night_spine` (`LEFT JOIN` order aggregates onto the spine) so any zero-order store-night retains its full ₹2,300 expense.
- The ₹2,300 fixed cost covers the entire 4-hour shift (`00:00–03:59 IST`). Hourly reports show **exact variable CM per order** alongside an order-weighted shift allocation view (clearly caveated as accounting allocation, not an hour-specific causal cost).

## 4. Experiment Statistical Methodology

- **Experimental unit:** `customer_id` (`42,000` assigned users on `2026-09-28`: `21,098` `free_delivery`, `20,902` `control`).
- **Estimand:** Strict **Intention-to-Treat (ITT)** — zero-order customers are retained in all denominators.
- **SRM check:** Two-sided chi-square goodness-of-fit against a 50/50 split overall and by city (`α = 0.01`).
- **Pre-treatment baseline balance assessment (`2026-08-03` to `2026-09-27`):** Historical behaviour comparison between assigned groups (**not** a separate randomized experiment), reporting standardized mean differences (`|SMD| < 0.10`), Welch t-test, Mann-Whitney U, and chi-square city balance.
- **Primary test & robustness suite for Q12 (`post_night_orders`):**
  - *Primary test:* **Welch's two-sided t-test** on customer-level means + **stratified customer-level bootstrap 95% CIs** (`n_boot = 5,000`, seed `20260928`) for both absolute difference and `%` relative lift.
  - *Welch's t-test:* Compares means allowing unequal variances; well-calibrated at `n = 42,000` via the Central Limit Theorem despite skew and zero-inflation.
  - *Customer-level permutation (randomisation) test:* Distribution-free finite-sample test of the sharp null by shuffling customer group labels (`n_perm = 10,000`, seed `20260928`), using add-one smoothing `p = (extreme_count + 1) / (n_perm + 1)` with minimum representable p-value `1 / 10,001 ≈ 0.0001`.
  - *Mann–Whitney U test:* Rank-based nonparametric test sensitive to stochastic dominance / distribution shift rather than purely mean difference (important under heavy mass at `0` orders).
- **Conditional AOV analysis (night & overall):** Computed as `SUM(gmv) / SUM(orders)` across ordering customers using a **user-level cluster bootstrap** (`n_boot = 5,000`, retaining all orders for each sampled customer — never treating individual orders as independent). Clearly labelled **conditional on ordering** due to potential selection/composition bias.
- **Confidence intervals:**
  - **Binary conversion proportions:** Wilson score 95% CIs per arm; **Newcombe (method 10)** 95% CI for `p_T - p_C`; two-proportion z-test.
  - **Continuous ITT outcomes (including Q12 primary):** Stratified customer-level bootstrap 95% CIs (resampling `free_delivery` and `control` independently with replacement, fixed seed `20260928`) for both absolute difference and `%` relative lift; Welch's t-test + 95% CI; Mann-Whitney U.
- **Multiplicity control:** Holm-Bonferroni adjusted p-values across all secondary ITT endpoints.
- **Weekly trends & novelty diagnostics:** Exact `42,000 × 8 = 336,000` user-week panel (zero-filled for inactive weeks). Weekly means always divide by **all assigned users** per group. Weekly bootstrap CIs and early-vs-late (`W1–W4` vs. `W5–W8`) CIs use a **joint customer-level cluster bootstrap** that draws customers once per replicate and retains all 8 weekly observations for each selected customer (never resampling individual customer-week rows independently). Also reports `treat × week` linear OLS with customer-clustered standard errors.
- **Economic metric distinction:** Primary economic experiment metric is **variable CM per assigned user** (unconfounded by fixed-cost allocation). Fully-loaded CM per assigned user is reported separately with an explicit caveat because allocating fixed ₹2,300/store-night per order shifts more overhead onto the higher-volume treatment arm.
- **Deferred item:** Optional demand forecasting (`src/forecasting.py`) is deferred per Phase 2 implementation priority until core analytics and experiment results are reviewed.

## 5. Known Assumptions & Limitations

1. **Flat discount assumption in break-even (`D`):** Break-even AOV solves for `A*` holding average rupee discount `D` fixed (consistent with the approved specification). In practice, percentage promos (`NIGHT15`) capped at ₹75 scale slightly with basket size until hitting the cap.
2. **Refunds in Q6/Q7 headline:** Excluded per literal `cost_sheet.json` formula; always inspect alongside the refund-adjusted sensitivity view.
3. **Order-level AOV in A/B test:** Conditional on ordering and subject to selection bias; report strictly as diagnostic.
4. **External spillover / network effects:** Assumes SUTVA (no rider-supply congestion spillover from increased treatment-arm demand onto control-arm SLAs within shared dark stores).
