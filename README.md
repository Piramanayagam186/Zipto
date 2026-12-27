# Night Owl | Zippto

Should Zippto expand midnight delivery or subsidize more orders with free delivery? This dashboard uses the India AI Open Round 2 Data Analyst dataset to measure shift profitability, test operating assumptions and evaluate a randomized fee waiver.

**Recommendation** — Hold expansion and end the blanket waiver. Keep paid service in stronger cities and randomize a minimum-basket waiver against paid delivery. Measure overall variable contribution per assigned customer and follow repeat orders after the offer ends.

| Submission | Access |
| --- | --- |
| Streamlit dashboard | Pending public deployment and verification |
| React dashboard and API | Pending public deployment and verification |
| Decision and evidence | [One-page CFO memo](submission/CFO-Memo.pdf) · [16-page report](submission/Night-Owl-Report.pdf) |
| Reproducible outputs | [Data quality](submission/data-quality.json) · [12 answers with executable SQL](submission/business-answers.csv) · [AI judgment](submission/AI-Judgment.md) |

## Findings

From 28 September to 22 November 2026 IST, 29,343 of 173,726 deliveries occurred between midnight and 04:00 exclusive.

* **Shift economics.** Night orders contributed ₹1,429,287 before ₹2,060,800 of scheduled overhead. The resulting ₹631,513 loss equals ₹21.52 per delivery. Observed volume was 32.75 deliveries per store-night against 47.22 needed to break even with the current mix.
* **Local decisions.** Bengaluru (−₹1.77 per order) and Mumbai (−₹9.41) are closest to break-even. Test pricing there. Review staffing and coverage first in Gurugram (−₹50.65) and Hyderabad (−₹52.14). These city comparisons are descriptive.
* **Experiment.** Across all 42,000 assigned customers, free delivery raised night orders per user by 14.86%, or 0.0966 (95% CI 0.0670 to 0.1273). Night variable contribution per user fell ₹12.48 (95% CI −₹14.12 to −₹10.82). The overall effect of −₹7.47 remains inconclusive after Holm adjustment (p = 0.0814). Lift weakened over eight weeks. Longer-term habit formation remains unknown.

## Architecture

```mermaid
flowchart LR
  I[Private v1.1 inputs] --> V[SHA-256 verification]
  V --> C[Phase 1 cleaning and validation]
  C --> D[(Private DuckDB)]
  D --> Q[Shared analytics and cost engine]
  R[Verified experiment and submission files] --> S[Streamlit]
  R --> A[FastAPI]
  Q --> S
  Q --> A
  A --> B[React on the same origin]
```

Both deployments work independently. Each builds its own database on writable storage. Streamlit reads Python modules directly. FastAPI serves the Vite bundle at `/`, hashed files under `/assets` and aggregate endpoints under `/api`. React uses relative requests and hash navigation. The Vite localhost proxy is used only by development and preview commands.

The stack uses Python 3.12, pandas, NumPy, PyArrow, DuckDB, Streamlit, Plotly, Pydantic, FastAPI, Uvicorn, React, TypeScript and ECharts. SciPy and statsmodels support offline analysis. The repository includes the experiment snapshot and finished PDFs so deployment needs neither resampling nor Windows report-generation fonts.

## Explore and reproduce the analysis

**[Ask Night Owl](docs/ask_night_owl.md)** is a rule-based analytics assistant at `/#ask` in React and `/ask_night_owl` in Streamlit. Ask for Q1–Q12, store profitability, experiment evidence or a cost change. Both dashboards use the same verified reports and scenario engine. Questions require no external AI service or additional deployment steps.

**Demand Insights** is available at `/#demand` in React and `/demand_insights` in Streamlit. Rebuild the [aggregate snapshot](reports/demand_insights.json) offline with `python -m src.demand` after preparing DuckDB. The [methods and backtests](docs/demand_insights.md) explain the cohort comparison and the four-week forecast. Both dashboards read the same snapshot. The deployment commands are unchanged.

* **Overview** filters by city, store, operating dates, hour band and assignment. **Simulator** changes volume, costs, fee and basket assumptions. Scenarios hold other inputs fixed and cannot establish how customers would respond.
* **Experiment Lab** uses the full randomized population including zero-order users. It checks the precomputed [experiment report](reports/experiment_report.json) against its release digest and expected schema. To release a revised snapshot, verify its inference and update `RELEASE_SHA256` in `src/experiment_view.py` using LF-normalized bytes.
* **Evidence Centre** presents the audit, all 12 answers, SQL and five public downloads. Each question identifies its 16-week or post-launch scope. The [methodology](docs/analytics_methodology.md) and [query directory](sql/) document metric lineage. Q11 requires the original local CSV at the repository root's `data/raw/` path.
* Normalize city names and convert legacy UTC timestamps to IST before duplicate comparisons. The 340,249 rows reconcile to 316,981 deliveries after removing 3,702 duplicates and 900 tests, separating 10,005 linked refunds and excluding 8,661 cancellations. Corrected fields can overlap these populations.
* Variable contribution uses the cost sheet's goods margin, discounts, delivery fees, packaging and hourly rider costs. Full night economics charge ₹2,300 once per scheduled store-night, including zero-order shifts (16 stores × 56 nights). Partial-hour selections report variable contribution. The official measure excludes refund debits. Matching refunds back to their original deliveries gives a separate sensitivity of −₹24.36 per night order.

## Private inputs and first startup

Use the organizer's **Zippto Night Owl v1.1** archive supplied with the challenge. The repository includes public aggregate evidence, code and [the nine expected file checksums](submission/data-quality.json). Keep customer-level data, archives, database files and credentials outside Git and public file hosting.

Choose one input method for a fresh instance.

1. For local reproduction, place the nine original files directly under `data/raw/`. Preserve the exact bytes, including line endings. This option supports the complete research and test suite.
2. On a host with a private filesystem, mount the original ZIP read-only and set `NIGHT_OWL_ARCHIVE` to its absolute path. The archive may be flat or contain one wrapper directory.
3. Only when the applicable dataset terms allow automated retrieval and hosted processing, set `NIGHT_OWL_DATASET_URL` to the **exact HTTPS URL** from the organizer brief. Enter the value in the hosting service's secret settings. The app pins the complete URL by SHA-256. No alternate URL, redirect or default network request is accepted.

If automation is disallowed, use authorized private storage on a suitable host. If hosted processing is disallowed, run locally and share only permitted aggregate reports. Avoid public mirrors, frontend environment variables and credentials in source files. Both source variables together are rejected on initialization.

[Provisioning](src/bootstrap.py) uses a 15-second socket timeout, a 90-second download budget and 48 MiB caps on both ZIP and expanded files. It rejects unexpected members, traversal, links and duplicate files. A file lock serializes initialization for processes sharing a filesystem. The pipeline works in private temporary storage, verifies its inputs and validates six database totals before an atomic rename. Normal completion or failure clears staging files. Warm requests reuse the checked database. Ephemeral hosts must be able to provision again after a restart.

A missing source leaves Experiment Lab and Evidence Centre accessible in Streamlit. FastAPI fails startup when the required database or release files are unavailable. To repair an invalid database, stop the service, move the existing database into private quarantine and restart with verified inputs. A failed check never overwrites the existing database.

## Local setup

Run commands from the repository root. Use a clean Python 3.12 environment. On Windows create it with `py -3.12 -m venv .venv` and activate with `.\.venv\Scripts\Activate.ps1`. On Linux use the following commands.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
```

For Streamlit alone, configure a private source as above and run the following. The optional preflight command allows verification before the first page visit.

```bash
python -m pip install -r requirements.txt
python -m pip check
python -m src.bootstrap
python -m streamlit run app/main.py --server.headless true --server.address 127.0.0.1 --server.port 8501
```

Open [local Streamlit](http://127.0.0.1:8501). For the production-style React service use a second activated terminal, Node 24.13.1 and npm 11.8.0. The API requirements include the root requirements.

```bash
python -m pip install -r api/requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
python -m uvicorn api.production:app --host 127.0.0.1 --port 4173 --workers 1
```

Open [local React](http://127.0.0.1:4173) and [API health](http://127.0.0.1:4173/api/health). Both dashboards serve aggregates only. The servers expose neither a file browser nor a user SQL endpoint. Keep static serving disabled in Streamlit and avoid adding wildcard CORS.

## Streamlit Community Cloud

Use [Community Cloud's deployment form](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy) once the reviewed release is available on GitHub.

| Setting | Value |
| --- | --- |
| Repository | `Piramanayagam186/Zipto` |
| Branch | `phase-6-deployment` after the maintainer pushes this revision |
| Main file | `app/main.py` |
| Advanced settings | Python 3.12 |
| Dependency and configuration files | Root `requirements.txt` and `.streamlit/config.toml` |
| Secrets | Root-level TOML entry shown below, subject to dataset authorization |

```toml
NIGHT_OWL_DATASET_URL = "<paste the exact organizer v1.1 ZIP URL here>"
```

Replace the placeholder before starting. Community Cloud reads [root-level secrets](https://docs.streamlit.io/develop/concepts/connections/secrets-management) as environment variables. A path on a developer's machine cannot provision Community Cloud. If URL retrieval is unavailable, use an approved host with a private mount for Streamlit. Start that service with `python -m streamlit run app/main.py --server.headless true --server.address 0.0.0.0 --server.port "$PORT"`.

## React and FastAPI on Render

Create one [Render web service](https://render.com/docs/web-services) on the same repository and branch. Choose Python, leave the root directory empty, set [PYTHON_VERSION](https://render.com/docs/python-version) to `3.12.10` and [NODE_VERSION](https://render.com/docs/node-version) to `24.13.1`. Configure one authorized input method in the runtime environment. Use a writable filesystem, one instance and one worker. Allow memory headroom above the roughly 600 MiB peak working set observed locally during Streamlit testing. Start with at least 1 GiB and check platform memory during a cold start. Set the health check path to `/api/health` and use platform HTTPS.

**Build command**

```bash
python -m pip install -r api/requirements.txt && npm --prefix frontend ci --include=dev && npm --prefix frontend run build
```

**Start command**

```bash
python -m uvicorn api.production:app --host 0.0.0.0 --port "$PORT" --workers 1
```

Keep the private source out of frontend builds. Keep `VITE_` prefixes off server-side secrets. Do not point a static site at the repository root. Only `frontend/dist/assets/` and the compiled index are served as app files.

## Verification and release checklist

For the full Python suite, stop local servers first. Use the original nine files under `data/raw/` and both sets of Python requirements. Run `python -m src.db` before pytest because SQL parity tests read intermediate Parquet files that production discards. The research pipeline writes local Parquet, audit files and DuckDB. Run the suite in a disposable checkout if preserving an existing database matters.

```bash
python -m pip install -r api/requirements.txt -r submission/requirements.txt
python -m pip check
python -m src.db
python -m pytest -q
```

For the browser suite, start both services on the local ports above and install Chrome. Run `npm --prefix frontend test`. See [submission reproduction](submission/README.md) for the offline PDF workflow.

| Phase 6 check | Observed result |
| --- | --- |
| Python 3.12.10 on Windows | 119 passed, including SQL parity, archive safety, concurrent initialization, release validation and PDF coverage |
| Clean install and production bundle | pip check passed, npm ci and TypeScript/Vite build passed |
| Browser suite | 24 Playwright tests passed in Chrome on the production bundle and Streamlit |
| Cold start | Two independent empty data directories populated from a private ZIP assembled from verified original files. Streamlit rendered Overview in about 22 seconds locally |
| Reports and privacy | Five byte-matched downloads, both PDFs rendered, eight private or unsupported paths returned HTTP 404. All nine input hashes matched |
| Linux x86-64 | Python 3.12 manylinux wheels installed into a cross-platform target and dependency markers checked on Windows. Native Linux execution and cloud resource limits remain unverified |

The configured network path was tested with simulated responses. The organizer's live ZIP and public hosting endpoints were not contacted for deployment.

1. Confirm submission eligibility, dataset permissions and the reviewed Git revision. Keep raw inputs, local databases and secrets excluded when publishing the code.
2. Install on Linux with the selected runtime, check the build logs, then deploy Streamlit first. For a private offline dependency smoke test use `python -m pytest -q tests/test_bootstrap.py` after installing API dependencies.
3. In a signed-out browser, confirm Overview shows 29,343 night deliveries and −₹21.52 per order. Change city and dates, reset the simulator, check 42,000 experiment assignments and expand Q12. Download both PDFs and the evidence files.
4. If deploying React, verify the health endpoint returns HTTP 200, load `/#experiment` and `/#evidence`, and confirm that raw and database paths return 404. Repeat after a cold restart.
5. Replace the pending links only after signed-out checks pass. Submit the verified live link and report with the requested summary, and monitor availability through the organizer's review period.
