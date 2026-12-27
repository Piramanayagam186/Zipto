# Night Owl Phase 3A

- [x] Inspect `phase-3-dashboard`, review the four unfinished frontend files, and confirm Streamlit and Plotly are installed in `.venv`.
- [x] Run the Phase 1 and 2 baseline suite. All 42 tests passed.
- [x] Finish the Executive Overview, including filters, city and store drill-down, charts, and the financial receipt.
- [x] Finish the Break-even Simulator with observed baselines, Phase 2 calculations, and scenario reset.
- [x] Reconcile dashboard aggregates with Phase 2 and exercise the overview filters, receipt units, scenario inputs, and reset.
- [x] Verify the desktop pages and 420 px layout in Chrome. The full suite passed with 47 tests.

## Local launch

Run from the repository root in PowerShell.

```powershell
& .venv/Scripts/python.exe -m streamlit run app/main.py --server.headless true --server.address 127.0.0.1 --server.port 8501
```

The app reads `data/processed/night_owl.duckdb`. The overview date picker covers the post-launch operating window. Simulator baselines use all cities or one selected city over that full window.

## Phase 3A.1

- [x] Record the original layout and interaction timings.
- [x] Apply the supplied Night Owl mark, lavender theme, compact navigation and synchronized filters.
- [x] Verify the final layouts, browser response, scenario reset and all 50 tests. See the [Phase 3A.1 review](phase_3a1_review.md).
