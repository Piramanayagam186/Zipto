# Phase 4 Experiment Lab

Use the [local startup commands](phase_3b.md#start-locally-in-powershell) and open [React](http://127.0.0.1:4173/#experiment) or [Streamlit](http://127.0.0.1:8501/experiment_lab). The lab always uses the full assigned population. Returning to Overview restores its filter scope.

## Evidence and refresh

Both applications use [the Phase 2 report](../reports/experiment_report.json) through `src/experiment_view.py`. The API returns the aggregate snapshot at `GET /api/experiment` and the weekly panel summary at `GET /api/experiment/weekly`. The React page requests the full snapshot once and reuses it for the chart, hover details and tables. Neither dashboard runs the statistical engine. A missing or inconsistent report produces an unavailable state. The API returns HTTP 503 in that case.

The report SHA-256 identifies the exact export served. Account age is a separate descriptive check. A read-only DuckDB query averages assignment date minus signup date by arm on the launch date. It supplies only two means and is omitted when the prepared data are unavailable or the two counts disagree with the report. The report has no source database fingerprint. If inputs change, refresh the prepared data and the report together.

To reproduce a candidate report from a prepared database, run this from the repository root. It writes into the ignored review directory so the checked-in evidence remains available for comparison.

```powershell
.\.venv\Scripts\python.exe -c "from pathlib import Path; from src.experiment import run_experiment_analysis, export_experiment_report; export_experiment_report(run_experiment_analysis(), Path('reports/phase_4/reproduced'))"
```

Use [the methodology](analytics_methodology.md) for the statistical definitions. The primary outcome uses all assigned users. The weekly bootstrap resamples customers within each arm and keeps all weeks of each sampled customer together. The bands are pointwise. The late-minus-early interval comes directly from the joint bootstrap. Its p-value uses customer-level changes. The UI shows small p-values as bounds because Phase 2 rounds some of them to six decimals.

The treatment table shows unadjusted intervals and both nominal and Holm-adjusted p-values for secondary intention-to-treat outcomes. The overall variable contribution interval excludes zero but the Holm-adjusted test misses the 5% threshold. Conditional AOV is a diagnostic subject to selection. Shared fixed overhead stays outside both treatment comparisons.

## Change list

| Files | Purpose |
| --- | --- |
| `src/experiment_view.py`, `api/main.py` | Shared validation, aggregate projection and typed routes |
| `requirements.txt`, `api/requirements.txt` | Share the existing Pydantic pin with the standalone Streamlit installation |
| `frontend/src/main.tsx`, `frontend/src/style.css` | Persistent navigation and preserved Overview state |
| `frontend/src/ExperimentLab.tsx`, `frontend/src/experiment.css`, `frontend/src/Charts.tsx` | Experiment page, tables and weekly chart |
| `frontend/src/schema.ts` | Generated from FastAPI OpenAPI |
| `app/main.py`, `app/components/theme.py`, `app/experiment_lab.py` | Streamlit navigation, phone header and report readout |
| `tests/test_experiment_api.py`, `frontend/tests/experiment.spec.ts` | API, SQL parity, Streamlit and browser checks |
| `.gitignore`, `docs/phase_4.md` | Ignore generated evidence and document reproduction |

## Verification

Run the Python suite before starting browser checks. The inherited cleaning tests rebuild the local prepared database. Run the production build and use the three local servers for Playwright.

```powershell
.\.venv\Scripts\python.exe -m pytest -q --basetemp .venv\pytest-phase4
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend test
```

The Playwright experiment checks save desktop, tablet, mobile, tooltip and Streamlit screenshots under `reports/phase_4/`. These are local review artifacts.
