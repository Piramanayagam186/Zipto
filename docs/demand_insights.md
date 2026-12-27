# Demand Insights

Run `python -m src.demand` from the repository root with the prepared v1.1 DuckDB file. Run `python -m pytest -q tests/test_demand.py` to reproduce and check the results. Only [aggregate results](../reports/demand_insights.json) leave DuckDB. FastAPI reads this file lazily at `/api/demand/behaviour` and `/api/demand/forecast`. Streamlit uses the same validated model. Restart the service when replacing a cached snapshot.

## Daytime ordering

All 42,000 customers were registered by 3 August 2026. The two windows run from 3 August through 27 September and 28 September through 22 November, each 56 days. Counts use the existing delivered view and local IST dates. Night runs from 00:00 through 03:59. Day covers the remaining hours. A left join retains customers with no deliveries. At least one delivered post-launch night order defines a night user. This classification stays fixed for the earlier window too.

| Cohort | Customers | Zero daytime orders before / after | Before | After | Change | Relative change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Night users | 8,968 | 1,193 / 1,228 | 3.454 | 3.439 | −0.015 | −0.43% |
| No night orders | 33,032 | 4,563 / 4,420 | 3.399 | 3.437 | +0.038 | +1.12% |

The night-user gap fell from +0.055 (+1.61%) to +0.002 (+0.05%) orders per customer. Relative gaps divide by the comparison cohort mean. Within-cohort changes divide by the corresponding pre-launch mean. The descriptive difference-in-differences is −0.053 (95% CI −0.114 to +0.008).

For each mean, the approximate 95% interval is the estimate ± 1.96 sample standard errors. For changes we first subtract each customer's own baseline, preserving within-customer dependence. Between-cohort variances add under independence. Intervals describe sampling variability under that assumption and omit shared store shocks. The cohorts self-select after launch. Selection, promotions and baseline purchasing can confound comparisons. There is no evidence here for budgeting an incremental daytime benefit or inferring a lasting habit.

## Four weeks of night deliveries

The 896 scheduled store-nights supply 56 consecutive observations per city, including any scheduled shifts with zero deliveries. The network total is 29,343. The 23 November refund tail contributes no observed operating night. The forecast runs from Monday 23 November to Sunday 20 December 2026.

All candidates train separately per city using complete Monday–Sunday weeks. The seasonal naive model repeats the last observed week at every horizon. The recent mean repeats the average of the last three matching weekdays. The trend candidate adds a penalized common weekly slope to each city's historical weekday means. With centered week index x and weekly average daily orders y, slope = sum(x × y) / (sum(x²) + 10). The fixed penalty reduces extrapolation in short windows. Weekday intercepts are unpenalized. Predictions are floored at zero.

Each candidate is refit through 18 October, 25 October, 1 November, 8 November and 15 November. Predictions use only training data, covering the next 4, 4, 3, 2 and 1 complete weeks respectively. These are 98 overlapping forecast-day evaluations, covering 35 distinct dates. The four lead weeks have 5, 4, 3 and 2 evaluations. Short leads receive more weight. MAE averages absolute errors. WAPE divides their sum by summed actual demand. Weekly metrics aggregate predictions and actuals before computing errors.

| Network model | Daily MAE | Daily WAPE | Weekly MAE | Weekly WAPE |
| --- | ---: | ---: | ---: | ---: |
| Seasonal naive | 23.84 | 4.68% | 94.00 | 2.63% |
| Recent weekday mean | 24.92 | 4.89% | 131.00 | 3.67% |
| Weekday + ridge trend | 20.88 | 4.09% | 93.56 | 2.62% |

Selection minimizes pooled daily network WAPE on unrounded forecasts. The selected model is refit on all eight weeks. Weekly performance is close to seasonal naive. Gurugram and Mumbai had lower daily error under the recent mean. We avoid tuning four separate winners on five cutoffs. The selected city forecasts share a model form and use local parameters. Each city has 56 observed nights but city-level errors are larger in percentage terms. Scores are selection estimates with no independent final holdout.

The four network point forecasts are 3,480, 3,439, 3,397 and 3,355. Within each week the largest fractional remainders receive the remaining orders after flooring city-day predictions, preserving the rounded weekly network estimate. All displayed totals sum these integers.

### Prediction intervals

For each city and the network, estimate residual weekly variability s around an ordinary straight line on eight weekly counts (six residual degrees of freedom). For h future weeks, w is the sum of the selected model's linear forecast weights on the eight historical weeks. The approximate 95% prediction half-width is t(0.975, 6) × s × sqrt(h + sum(w²)). The first term under the square root accounts for new weekly shocks and the second for uncertainty in the estimated mean. Use h = 1 for each weekly estimate and h = 4 for the total. Bounds round outward and stop at zero. Network intervals use actual network residual variation, preserving same-week city co-movement.

The 28-day planning range is 12,835–14,507 orders. The approximation assumes independent, roughly normal weekly errors with stable variance and negligible shrinkage bias. It ignores model-selection risk, structural breaks and future promotion changes. Eight weeks cannot establish annual seasonality or verify 95% coverage. Treat the range as a planning aid.
