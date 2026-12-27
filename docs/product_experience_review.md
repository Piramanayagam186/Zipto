# Night Owl product experience review

## Product changes

- The application header keeps the supplied owl mark, wordmark, active destination and menu toggle visible. The sidebar starts collapsed and retains its state as users move between pages. Keyboard and pointer navigation use the same toggle.
- The overview reads from one applied scope. It shows margin before fixed overhead, the contribution shortfall, city-level losses, and the financial receipt. City actions apply the global city filter and reveal its stores. A filter change refreshes the full analytical view so a store table from the previous scope cannot linger beside new results.
- Weekly trading starts on a night-volume line. The in-chart menu switches to a shared day and night scale, night share, or total contribution without a server rerun. The weekly table groups both periods into each week, flags partial weeks, and offers a detailed CSV.
- Hourly demand uses chronological IST intervals, a shaded night window, and a scoped denominator for each hour’s share. The data view distinguishes excluded hours, zero selected orders, and hours with no source records in the selected dates.
- The simulator pairs a volume slider with a precise orders field. The summary compares observed and modeled contribution, shows the volume gap, and reports the minimum whole orders required. The curve includes the observed volume at scenario costs, selected volume, and the break-even point when in range.
- Financial, trend and comparison tables share semantic headers, aligned tabular numbers, formatted INR and a readable mobile presentation. Users can disclose chart data with the keyboard or by touch.

## Browser response

Headless Chrome at 1536 × 864 on the same development laptop and DuckDB snapshot. Measurements start with the browser control event and end on the animation frame after the affected result updates. Repeated interactions are medians of five samples. The first city change is a single sample after the overview loads.

| Interaction | Before | After |
| --- | ---: | ---: |
| First Bengaluru selection | 173 ms | 145 ms |
| Alternate between Bengaluru and all cities | 133 ms | 156 ms |
| Toggle receipt units | 83 ms | 66 ms |
| Change simulator order volume | 82 ms | 89 ms |

Alternating city filters took 23 ms longer in this run. Filters refresh the scope as a unit, with cached data and three analytical charts. Scenario and receipt edits stay within fragments. All four chart hover checks and the weekly chart’s metric switch sent no Streamlit WebSocket messages.

## Verification

- 74 tests passed, including the existing 50. The new filter matrix covers all seven hour bands crossed with all three cohort options at a selected city, store and date range.
- Desktop checks covered 1536 × 864, 1366 × 768 and 1920 × 1080. Tablet and mobile checks covered widths of 768 px, 420 px and 390 px. The scope, chart data views, sidebar state, keyboard toggle, brand placement, simulator edit and reset were exercised in Chrome.
- The delivered figures use the existing DuckDB results and Phase 2 calculations. Browser samples include Hyderabad’s −₹52.14 contribution per night order, 12,281 midnight-hour orders as 7.1% of selected orders, and a modeled threshold of 47.22 orders per store-night, requiring 48 whole orders.

## Evidence

| View | Before | After |
| --- | --- | --- |
| Executive Overview | [Desktop](../reports/experience_overhaul/before-overview.png) | [Desktop, collapsed navigation](../reports/experience_overhaul/after-overview.png) |
| Break-even Simulator | [Desktop](../reports/experience_overhaul/before-simulator.png) | [Desktop](../reports/experience_overhaul/after-simulator.png) |
| Navigation | | [Desktop expanded](../reports/experience_overhaul/navigation-expanded.png) · [Mobile collapsed](../reports/experience_overhaul/mobile-collapsed.png) · [Mobile expanded](../reports/experience_overhaul/mobile-expanded.png) |
| Chart tooltips | | [City](../reports/experience_overhaul/hover-city.png) · [Weekly](../reports/experience_overhaul/hover-weekly.png) · [Hourly](../reports/experience_overhaul/hover-hourly.png) · [Simulator](../reports/experience_overhaul/hover-simulator.png) |
| Tables | | [Weekly and hourly](../reports/experience_overhaul/weekly-and-hourly-tables.png) · [Store comparison](../reports/experience_overhaul/store-table.png) |
| Weekly metric menu | | [Contribution view](../reports/experience_overhaul/weekly-contribution.png) |

## Technical limits

- Filter and scenario changes still involve a Streamlit round trip. The local DuckDB cache resets when the app process restarts.
- Hourly coverage is inferred from records available in the reporting dates. Unobserved hours remain unavailable in the data view.
- When the break-even threshold is far beyond the scenario range, the simulator reports its exact value beside the curve.
- The pinned Streamlit release supplies the native sidebar controls used by the application header. Shell interactions should be rechecked when upgrading Streamlit.

## Launch

Run from the repository root in PowerShell.

```powershell
& .venv/Scripts/python.exe -m streamlit run app/main.py --server.headless true --server.address 127.0.0.1 --server.port 8501
```
