# Phase 3B
- [x] Review inherited changes, guardrails, SQL and scenario engine. Capture raw hashes.
- [x] Implement aggregate API and parity checks.
- [x] Build React overview, charts and simulator.
- [x] Verify both apps, measurements, screenshots and checksums.

## Start locally in PowerShell

Use separate terminals from the repository root. Tested with Python 3.12 and Node 24.13.1. The existing prepared database is required at `data/processed/night_owl.duckdb`. Dependency installation is only necessary for a fresh environment.

```powershell
& .\.venv\Scripts\python.exe -m pip install -r api\requirements.txt
npm.cmd --prefix frontend ci
```

Start the API in the first terminal.

```powershell
& .\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Build and preview the production frontend in the second terminal at [port 4173](http://127.0.0.1:4173/).

```powershell
Set-Location frontend
npm.cmd run build
npm.cmd run preview -- --host 127.0.0.1 --port 4173 --strictPort
```

For interactive development, run `npm.cmd run dev -- --host 127.0.0.1 --port 5173` from frontend. Both Vite servers forward /api to the backend.

Start the separate [Streamlit fallback](http://127.0.0.1:8501/) in a third terminal.

```powershell
& .\.venv\Scripts\python.exe -m streamlit run app/main.py --server.headless true --server.address 127.0.0.1 --server.port 8501
```

## Architecture and endpoints

The React client uses TanStack Query for filter-aware requests, Lucide icons, local CSS and modular ECharts. The original PNG is imported directly and its transparent padding is clipped with CSS. Navigation preserves the overview and its scroll position. Inspection and receipt units stay local. Scenario queries include all inputs and the dataset version, use abort signals and keep the previous result paired with its original inputs during a 90 ms debounce.

FastAPI exposes [Swagger UI](http://127.0.0.1:8000/docs), [ReDoc](http://127.0.0.1:8000/redoc) and [OpenAPI JSON](http://127.0.0.1:8000/openapi.json). Regenerate frontend types from the running API with `npx.cmd openapi-typescript http://127.0.0.1:8000/openapi.json -o src/schema.ts` in frontend.

| Route | Contents |
| --- | --- |
| GET /api/health | Dataset file availability and revision |
| GET /api/filters | City/store relationships, operating bounds, hours and cohorts |
| GET /api/overview | KPIs, operating signals, day and night, city and store performance, receipt, weekly and hourly views |
| GET /api/export/{section} | UTF-8 CSV for cities, stores, weekly or hourly. Optional inspect_city limits stores. Weekly detail includes cost and GMV fields. |
| GET /api/simulator | Full post-launch city baseline across all users, optional city parameter |
| POST /api/simulator | Validated assumptions, observed and simulated economics, thresholds and sampled curve. No persistence. |

The overview and exports accept city, store_id, start_date, end_date, hour_band and experiment_group. Weeks resolve to inclusive IST date ranges. Invalid combinations return 422. The API calls src/dashboard_data.py with validated scopes and reuses one isolated read-only DuckDB connection per uncached bundle. Striped locks deduplicate identical cold reports and bound parallel report work. A bounded process cache keys reports by scope and database file revision. Active clients recheck metadata every minute. City and store results include no individual customer records.

The simulator calls src/unit_economics.py for contribution and break-even. It always identifies the full city baseline, even if opened from a store, cohort or date subset. Zero orders retain the shift expense. Hour slices and experiment groups leave overhead unallocated. Both apps use the same weekly and hourly projections moved from app/trading.py into src/trading_views.py. Phase 1 and 2 formulas, SQL and raw files remain unchanged.

## Verification

From the root, with local Chrome installed and the three servers running for browser checks, use the following commands.

```powershell
& .\.venv\Scripts\python.exe -m pytest -q --basetemp .venv\pytest-3b
npm.cmd --prefix frontend test
```

86 Python tests passed, including 74 inherited tests and 12 new API cases. Eight Playwright checks passed using Chrome at 1920, 1440, 1280, 768 and 390 px. Both applications rendered. The checks cover local inspection across four cities, receipt switching, scope changes, no page overflow, chart cursor tracking without requests, touch, delayed responses, scroll restoration, refund sensitivity, zero volume and restore. The nine raw input SHA-256 values matched before and after. The original and built logo hashes also matched. The official SQL checks reproduced 173,726 delivered orders, 29,343 night orders and −₹21.52 per night order.

| Local Chrome measurement | Streamlit | React production preview |
| --- | ---: | ---: |
| Navigation to visible city chart, fresh browser context | 1,622 ms | 212 ms |
| First Bengaluru selection in that context | 137 ms | 128 ms |
| Cached city change | 126 ms | 10 ms |
| Receipt unit change | 54 ms | 12 ms |
| Simulator edit including debounce | 89 ms¹ | 111 ms |

Repeated changes are medians of five samples from the event through the frame after the relevant DOM update. First-load and first-selection times are single samples on running services. Streamlit city timing observes the scope caption, React observes the contribution value. ¹The simulator comparison uses the [previous Streamlit benchmark](product_experience_review.md). The new measurement uses numeric edits and includes the debounce, so the difference is indicative.

A second run after restarting FastAPI with empty caches took 425 ms to the chart and 143 ms for the first city change. This excludes server process startup. The 120-frame synthetic cursor sweep recorded 145 and 140 requestAnimationFrame callbacks/s in the two runs. This is a headless scheduling measurement, not a physical display FPS guarantee. Cached changes and initial navigation met the requested local targets. No remote network, production concurrency or physical mobile hardware was benchmarked.

Review the [desktop overview](../reports/phase_3b/overview-1440.png), [laptop](../reports/phase_3b/overview-1280.png), [mobile overview](../reports/phase_3b/overview-390.png), [desktop simulator](../reports/phase_3b/simulator-1440.png), [mobile simulator](../reports/phase_3b/simulator-390.png) and [city tooltip](../reports/phase_3b/tooltip.png).

## Deployment notes and limits

Serve frontend/dist as static files behind HTTPS, proxy /api to a private Uvicorn service and restrict API and documentation access before exposure. Mount the prepared database read-only, keep raw files outside the web root, and publish new snapshots atomically. Start with one worker and measure load before adding more because caches are process-local. Enable static compression and long caching for fingerprinted assets. Vite preview is for local verification only. Vite reports third-party use-client directive warnings in this browser-only build. The largest emitted JavaScript chunk is 336 KB uncompressed.

Hour availability is inferred from recorded deliveries in the selected dates. Wide tables scroll within their regions on phones. Scenario inputs display rounded defaults while preserving original precision until edited. The API caps amount inputs at one billion and accepts zero or volumes of at least 0.000001. No deployment, commits or pushes were performed.
