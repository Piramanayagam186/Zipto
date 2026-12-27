# Night Owl submission

Start with [the 16-page operating review](Night-Owl-Report.pdf) and [the single-page CFO memo](CFO-Memo.pdf). Both use the original Zippto v1.1 data and the post-launch window from 28 September through 22 November 2026 IST for operating comparisons.

| Evidence | Where to find it |
| --- | --- |
| M1 | Page 2, [reproducible quality audit](data-quality.json) and the Data Quality tab |
| M2 | Pages 3–4 and the city and hour tables below the Business Questions |
| M3 | Pages 7–16 and [the 12 original questions, results and SQL](business-answers.csv) |
| M4 | Page 5 and the existing Experiment Lab |
| M6 | [CFO decision memo](CFO-Memo.pdf) |
| M7 | Page 6 and [AI judgment](AI-Judgment.md) |

The CSV contains one row per question. Use a CSV reader that supports quoted multiline fields. Copy the SQL column or the dashboard code block into DuckDB with the prepared database open. Run from the project root for Q11, which reads the original CSV. Questions 4, 5, 6, 8, 9 and 12 use the full wording from questions.md where the summary registry abbreviated it. Some other punctuation and wording may also differ from the summary registry. The saved answer numbers and query text are unchanged.

## Reproduction

The [dashboard guide](../docs/phase_3b.md) covers starting the services. Open [React](http://127.0.0.1:4173/#evidence) or [Streamlit](http://127.0.0.1:8501/evidence_centre). Both read the aggregate evidence.json file and the five named downloads. They do not need a PDF library. The original inputs, processed database and customer records stay outside this directory.

Run these commands from the repository root to rebuild the submission with the same local inputs, Python environment and Windows fonts. The PDF dependency is only for generating and checking documents. The report writer uses Segoe UI and Consolas on Windows.

```powershell
.\.venv\Scripts\python.exe -m pip install -r submission/requirements.txt
.\.venv\Scripts\python.exe -m src.db
.\.venv\Scripts\python.exe -m src.submission
```

The last command compares the 12 read-only query results to the existing Phase 2 reports and builds the evidence snapshot, CSV, audit and PDFs. It requires the original questions, raw inputs, prepared DuckDB and saved analytics reports. For changed inputs, regenerate those reports and review the written recommendations before publishing. The prose and the AI judgment refer to this dataset. The raw integrity comparison describes the export time. The application does not read raw customer files on a page visit.

## Reconciliation notes

- The original Markdown export treated unescaped pipes in six summaries as additional cells. The fix escapes the separators only in the summary table. CSV, JSON and SQL retain their original content.
- The project history shows the duplicate safeguard and regression tests, without a separate pre-fix revision. Replaying the comparison on canonical city names demonstrates why exact copies must use raw fields.
- The source hourly report has 22 observed hours. The city matrix exposes all 24 hours with unavailable values at 04:00 and 05:00. Full-shift costs come from the schedule. Hourly variable margins use the existing dashboard SQL and reconcile to the cost report.
- The overall contribution difference has a nominal interval below zero but a Holm-adjusted p-value above 0.05. The operating recommendation uses that distinction.

## File inventory

| Change | Files |
| --- | --- |
| New shared code | src/evidence.py, src/build_evidence.py, src/submission.py |
| New dashboards and tests | app/evidence_centre.py, frontend/src/EvidenceCentre.tsx, frontend/src/evidence.css, frontend/tests/evidence.spec.ts, tests/test_evidence.py |
| Existing integration | api/main.py, app/main.py, app/components/theme.py, frontend/src/main.tsx, frontend/src/schema.ts, frontend/src/style.css |
| Export correction and exclusions | src/analytics_sql.py, reports/q1_q12_answers.md, .gitignore |
| Submission directory | Night-Owl-Report.pdf, CFO-Memo.pdf, business-answers.csv, data-quality.json, AI-Judgment.md, evidence.json, requirements.txt, README.md |

Local browser screenshots and rendered page checks are under reports/phase_5, excluded from Git.
