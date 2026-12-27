# Night Owl Phase 3A.1 review

The refinement covers Executive Overview and Break-even Simulator. DuckDB remains the read-only data source, and the Phase 2 contribution, break-even, refund, fixed-cost and experiment definitions still apply.

## Findings and changes

| Area | Finding | Change |
| --- | --- | --- |
| First screen | Streamlit’s header and the main container’s top padding put the desktop title 82 px below the top. Radio navigation and filters filled the 300 px sidebar. | The title starts at 24 px on desktop. A 232 px sidebar contains the original owl mark and two page links. Filters sit in a separate toolbar. |
| Filter scope | The old overview reran its queries after every widget event. A changed widget could appear while results from the previous run were still on screen. Widget-local state also disappeared on page changes. | One applied scope drives the label and every result. City drill-down updates the same filter as the toolbar, invalid stores clear, and selections persist across pages. Incomplete date ranges replace results with a status message until both dates are present. |
| Receipt and trends | Changing display units resent the page and repeated queries. Closed panels and inactive tabs still built their tables. | Separate receipt and weekly-chart fragments, with data tables built only when opened. The receipt keeps aligned INR figures and explicitly labels variable contribution for scopes that exclude fixed overhead. |
| Simulator | Scenario edits rebuilt the baseline through the full overview query. Browser testing also found that clearing widget state could reset the result while leaving an old number visible. | The baseline uses a dedicated query path, and scenario edits stay in a fragment. Reset writes observed values back into the controls. At zero volume, the receipt shows the fixed loss per shift and per-order contribution is undefined. |
| Assets | The original app requested three font families from Google and used a temporary blue logo. | System fonts render locally. The supplied transparent artwork appears in the sidebar, receipts and favicon. Small display copies are derived in memory while the original PNG stays intact. |

## Backend timings

Medians in milliseconds from separate local command-line runs on the same DuckDB dataset. Seven samples for uncached reads, 15 for warm cache lookups, and 100 for the financial formula. Timings include client-side Python overhead and vary with laptop load.

| Operation | Before | After |
| --- | ---: | ---: |
| Filter metadata lookup | 140.58 | 0.10 cached |
| Overview, all cities, uncached | 186.06 | 126.53 |
| Overview, Bengaluru, uncached | 827.17 | 80.44 |
| Overview, Bengaluru, cached | — | 0.56 |
| Observed simulator baseline, uncached | 871.29 | 32.55 |
| Observed city baseline, cached | — | 0.11 |
| Phase 2 break-even function | 0.004 | 0.004 |

## Browser response and verification

Headless Chrome tested the app at 1536 × 864 on the development laptop. Timings start with the control event and end at the next animation frame after the summary or receipt updates. Each repeated operation uses the median of five measured interactions. The first city change is a single cold sample after the main page loads.

| Interaction | Before | After |
| --- | ---: | ---: |
| First Bengaluru selection | 1,135 ms | 148 ms |
| Alternate between all cities and Bengaluru | 229 ms | 102 ms |
| Toggle between per-order and total receipt | 217 ms | 65 ms |
| Change scenario order volume | 223 ms | 84 ms |

Chrome rendered both pages at 1920 × 1080, 1536 × 864, 1366 × 768, 768 px, 390 px and 420 px. Checks covered horizontal overflow, clipped values, mobile keyboard navigation, the favicon, receipt scroll position, and the visible scenario reset. The full automated suite passed with 50 tests, including all 47 existing tests.

- [Executive Overview at 1920 × 1080](../reports/phase_3a1/executive-overview.png)
- [Break-even Simulator at 1920 × 1080](../reports/phase_3a1/break-even-simulator.png)
- [Executive Overview at 390 px](../reports/phase_3a1/executive-overview-mobile.png)

## Changed files

- Navigation and native theme configuration use `app/main.py` and `.streamlit/config.toml`.
- The pages and shared presentation use `app/overview.py`, `app/simulator.py`, and the brand, chart, financial and theme modules in `app/components/`.
- Scope-keyed caching and the optimized read path use `app/data.py`, `src/dashboard_data.py` and the cost-sheet reader in `src/unit_economics.py`.
- Regression coverage lives in `tests/test_dashboard_app.py` and `tests/test_dashboard_data.py`. The original artwork lives in `assets/night-owl-logo.png`.

## Operating limits

- Overview controls cover the configured post-launch reporting window in the local DuckDB snapshot. Simulator baselines cover the full window at network or city level.
- Contribution per order is undefined at zero volume. Hour and cohort slices show variable contribution. Full night shifts across all users carry fixed store overhead.
- Streamlit still runs a server round trip for filter changes and scenario edits. The analytical cache is process-local and repopulates after restart. The dashboard invalidates cached values when the database file’s revision changes.

## Local launch

```powershell
& .venv/Scripts/python.exe -m streamlit run app/main.py --server.headless true --server.address 127.0.0.1 --server.port 8501
```
