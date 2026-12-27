"""Read-only DuckDB SQL analytics engine for Zippto Night Owl Intelligence (Q1-Q12).

All official business queries live in `sql/` as standalone, auditable `.sql` files.
This module loads them, resolves portable paths via `src/config.py`, executes them
against DuckDB in read-only mode, and returns structured results ready for
testing, reporting, dashboards, and grounded AI Q&A.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from src.config import DUCKDB_PATH, PROJECT_ROOT, RAW_DATA_DIR, RAW_FILES

SQL_DIR: Path = PROJECT_ROOT / "sql"
REPORTS_DIR: Path = PROJECT_ROOT / "reports"
RAW_ORDERS_SQL_TOKEN: str = "data/raw/orders.csv"


@dataclass(frozen=True)
class QuestionSpec:
    """Metadata linking an official business question to its SQL file."""

    question_id: str
    number: int
    question: str
    sql_file: str
    definition_notes: str


QUESTION_SPECS: tuple[QuestionSpec, ...] = (
    QuestionSpec(
        "Q1",
        1,
        "How many delivered orders are there after cleaning (all 16 weeks)?",
        "q01_delivered_orders.sql",
        "Deduplicated, non-test, status = DELIVERED across all 16 weeks (2026-08-03 to 2026-11-22 IST).",
    ),
    QuestionSpec(
        "Q2",
        2,
        "What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.",
        "q02_net_gmv_by_city.sql",
        "Post-launch delivered orders; refunds attributed to parent order IST date and city.",
    ),
    QuestionSpec(
        "Q3",
        3,
        "What share of orders since launch are night orders (%)?",
        "q03_night_order_share.sql",
        "Night = 00:00-03:59 IST; Day = all other hours; delivered orders on or after 2026-09-28 00:00 IST.",
    ),
    QuestionSpec(
        "Q4",
        4,
        "What is the average order value (GMV) of night and day orders since launch?",
        "q04_aov_night_vs_day.sql",
        "Decision 5: AOV = average gross GMV of delivered orders (before discounts and refunds).",
    ),
    QuestionSpec(
        "Q5",
        5,
        "What is the on-time % (delivered within promised minutes) for night and day since launch?",
        "q05_ontime_pct_night_vs_day.sql",
        "Decision 5: delivered_minutes <= promised_minutes (never hardcodes promised duration). Note: night (15 min) and day (10 min) are evaluated against different service promises and should not be compared as if sharing the same SLA threshold.",
    ),
    QuestionSpec(
        "Q6",
        6,
        "What is the contribution margin per order for night and day orders since launch?",
        "q06_contribution_margin_night_vs_day.sql",
        "Decision 2 official formula: 0.22*(GMV - discount) + delivery_fee - rider_cost - packaging - fixed night store cost (896 store-nights). Refunds excluded from headline.",
    ),
    QuestionSpec(
        "Q7",
        7,
        "Which city has the most negative contribution margin per night order?",
        "q07_city_night_contribution_margin.sql",
        "Official headline formula aggregated from store_night_spine by city; zero-order nights retain INR 2,300 cost.",
    ),
    QuestionSpec(
        "Q8",
        8,
        "What is the night repeat rate (% of night customers with >= 2 night orders since launch)?",
        "q08_night_repeat_rate.sql",
        "Denominator = distinct customers with >= 1 delivered night order since launch.",
    ),
    QuestionSpec(
        "Q9",
        9,
        "What is the refund rate (refunded GMV as % of GMV) for night and day since launch?",
        "q09_refund_rate_night_vs_day.sql",
        "Refunds inherit parent order IST date and night/day classification (avoids 6-hour lag spillover).",
    ),
    QuestionSpec(
        "Q10",
        10,
        "How many duplicate order rows did you remove?",
        "q10_duplicate_rows_removed.sql",
        "Decision 4: 3,702 total duplicate extra raw rows removed after normalization & equivalence check (3,685 non-test + 17 test).",
    ),
    QuestionSpec(
        "Q11",
        11,
        "How many raw rows have timestamps stamped in UTC?",
        "q11_raw_utc_rows.sql",
        "Count on raw orders.csv rows with UTC 'Z' suffix (1:1 match with source_system = 'legacy_pos').",
    ),
    QuestionSpec(
        "Q12",
        12,
        "Experiment: night orders per assigned user (free_delivery vs control) since launch and % lift.",
        "q12_experiment_night_orders_per_user.sql",
        "Strict Intention-to-Treat (ITT) across all 42,000 assigned users including zero-order users.",
    ),
)


def resolve_sql_text(
    sql_filename: str,
    sql_dir: Path = SQL_DIR,
    raw_dir: Path = RAW_DATA_DIR,
) -> str:
    """Load a `.sql` file and resolve portable raw CSV references via `config.py`."""
    sql_path = sql_dir / sql_filename
    if not sql_path.exists():
        raise FileNotFoundError(f"SQL file not found: {sql_path}")
    sql_text = sql_path.read_text(encoding="utf-8")

    # Resolve raw orders.csv portably (never hardcode Windows paths inside SQL files).
    if RAW_ORDERS_SQL_TOKEN in sql_text:
        raw_orders_path = (raw_dir / RAW_FILES["orders"]).resolve().as_posix()
        escaped = raw_orders_path.replace("'", "''")
        sql_text = sql_text.replace(f"'{RAW_ORDERS_SQL_TOKEN}'", f"'{escaped}'")
    return sql_text


def run_query_file(
    sql_filename: str,
    db_path: Path = DUCKDB_PATH,
    sql_dir: Path = SQL_DIR,
    raw_dir: Path = RAW_DATA_DIR,
) -> pd.DataFrame:
    """Execute a `.sql` file against DuckDB strictly in read-only mode."""
    sql_text = resolve_sql_text(sql_filename, sql_dir=sql_dir, raw_dir=raw_dir)
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        return con.execute(sql_text).fetchdf()
    finally:
        con.close()


def _summarize_answer(spec: QuestionSpec, df: pd.DataFrame) -> str:
    """Build a crisp, human-readable one-line answer string from actual SQL output."""
    qid = spec.question_id
    if qid == "Q1":
        return f"{int(df.loc[0, 'delivered_orders_all_16_weeks']):,} delivered orders"
    if qid == "Q2":
        parts = [
            f"#{int(r['city_rank'])} {r['city']}: INR {r['net_gmv_inr']:,.2f}"
            for _, r in df.iterrows()
        ]
        return " | ".join(parts)
    if qid == "Q3":
        r = df.iloc[0]
        return (
            f"{r['night_order_share_pct']:.2f}% "
            f"({int(r['night_orders']):,} of {int(r['total_orders']):,})"
        )
    if qid == "Q4":
        return " | ".join(
            f"{r['period_bucket']}: INR {r['aov_gross_gmv_inr']:,.2f}"
            for _, r in df.iterrows()
        )
    if qid == "Q5":
        return " | ".join(
            f"{r['period_bucket']}: {r['on_time_pct']:.2f}% (promised {r['avg_promised_minutes']:.0f} min)"
            for _, r in df.iterrows()
        )
    if qid == "Q6":
        return " | ".join(
            f"{r['period_bucket']}: INR {r['cm_official_per_order_inr']:,.2f}/order"
            for _, r in df.iterrows()
        )
    if qid == "Q7":
        r = df.iloc[0]
        return f"{r['city']} (INR {r['cm_official_per_order_inr']:,.2f}/night order)"
    if qid == "Q8":
        r = df.iloc[0]
        return (
            f"{r['night_repeat_rate_pct']:.2f}% "
            f"({int(r['repeat_customers']):,} of {int(r['night_customers']):,})"
        )
    if qid == "Q9":
        return " | ".join(
            f"{r['period_bucket']}: {r['refund_gmv_rate_pct']:.2f}%"
            for _, r in df.iterrows()
        )
    if qid == "Q10":
        r = df.iloc[0]
        return (
            f"{int(r['duplicate_rows_removed_total']):,} total "
            f"({int(r['duplicate_rows_removed_non_test']):,} non-test, "
            f"{int(r['duplicate_rows_removed_test']):,} test)"
        )
    if qid == "Q11":
        r = df.iloc[0]
        return f"{int(r['raw_rows_stamped_utc']):,} raw UTC rows (of {int(r['total_raw_rows']):,})"
    if qid == "Q12":
        r = df.iloc[0]
        return (
            f"free_delivery: {r['free_delivery_orders_per_user']:.4f} | "
            f"control: {r['control_orders_per_user']:.4f} | "
            f"lift: {r['lift_pct']:+.2f}%"
        )
    raise ValueError(f"Unknown question_id: {qid}")


def get_official_answers(
    db_path: Path = DUCKDB_PATH,
    sql_dir: Path = SQL_DIR,
    raw_dir: Path = RAW_DATA_DIR,
) -> list[dict[str, Any]]:
    """Run all 12 official SQL queries and return structured answer records."""
    con = duckdb.connect(str(db_path), read_only=True)
    results: list[dict[str, Any]] = []
    try:
        for spec in QUESTION_SPECS:
            raw_sql_text = (sql_dir / spec.sql_file).read_text(encoding="utf-8").strip()
            exec_sql_text = resolve_sql_text(spec.sql_file, sql_dir=sql_dir, raw_dir=raw_dir)
            df = con.execute(exec_sql_text).fetchdf()
            results.append(
                {
                    "question_id": spec.question_id,
                    "number": spec.number,
                    "question": spec.question,
                    "sql_file": f"sql/{spec.sql_file}",
                    "sql_text": raw_sql_text,
                    "answer_summary": _summarize_answer(spec, df),
                    "definition_notes": spec.definition_notes,
                    "data": df,
                }
            )
    finally:
        con.close()
    return results


def export_answer_reports(
    answers: list[dict[str, Any]],
    output_dir: Path = REPORTS_DIR,
) -> dict[str, Path]:
    """Export official Q1-Q12 answers as CSV, JSON, and Markdown."""
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. Flat CSV summary table
    csv_rows = [
        {
            "question_id": a["question_id"],
            "question": a["question"],
            "answer_summary": a["answer_summary"],
            "sql_file": a["sql_file"],
            "definition_notes": a["definition_notes"],
        }
        for a in answers
    ]
    csv_path = output_dir / "q1_q12_answers.csv"
    pd.DataFrame(csv_rows).to_csv(csv_path, index=False)

    # 2. Full JSON with tabular result rows & SQL text
    json_payload = [
        {
            "question_id": a["question_id"],
            "number": a["number"],
            "question": a["question"],
            "answer_summary": a["answer_summary"],
            "sql_file": a["sql_file"],
            "definition_notes": a["definition_notes"],
            "sql_text": a["sql_text"],
            "rows": json.loads(a["data"].to_json(orient="records", date_format="iso")),
        }
        for a in answers
    ]
    json_path = output_dir / "q1_q12_answers.json"
    json_path.write_text(json.dumps(json_payload, indent=2), encoding="utf-8")

    # 3. Human-readable Markdown answer report with exact SQL queries
    lines = [
        "# Zippto Night Owl Intelligence — Official Q1–Q12 Answer Table",
        "",
        "All queries executed read-only against `data/processed/night_owl.duckdb` "
        "(with Q11 reading raw `data/raw/orders.csv` via portable relative path).",
        "",
        "| ID | Question | Answer | SQL File |",
        "| :---: | :--- | :--- | :--- |",
    ]
    for a in answers:
        summary = a["answer_summary"].replace("|", r"\|")
        lines.append(
            f"| **{a['question_id']}** | {a['question']} | {summary} | `{a['sql_file']}` |"
        )
    lines.append("")
    lines.append("## Exact SQL Queries & Full Outputs")
    for a in answers:
        lines.extend(
            [
                "",
                f"### {a['question_id']}: {a['question']}",
                f"- **Answer:** {a['answer_summary']}",
                f"- **Notes:** {a['definition_notes']}",
                f"- **Source:** `{a['sql_file']}`",
                "",
                "```sql",
                a["sql_text"],
                "```",
            ]
        )
    md_path = output_dir / "q1_q12_answers.md"
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {"csv": csv_path, "json": json_path, "md": md_path}


def main() -> None:
    """CLI entrypoint to run and print all 12 official SQL answers."""
    answers = get_official_answers()
    paths = export_answer_reports(answers)
    print("=== Official Q1-Q12 Answers (DuckDB read-only) ===")
    for a in answers:
        print(f"{a['question_id']}: {a['answer_summary']}")
    print(f"Exported: {', '.join(str(p) for p in paths.values())}")


if __name__ == "__main__":
    main()
