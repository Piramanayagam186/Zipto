"""Public aggregate snapshot shared by FastAPI, Streamlit and the submission writer."""
from pathlib import Path

from pydantic import BaseModel, Field

from src.config import PROJECT_ROOT

SUBMISSION = PROJECT_ROOT / "submission"
DOWNLOADS = {
    "report": ("Submission report", "Night-Owl-Report.pdf", "application/pdf"),
    "memo": ("CFO memo", "CFO-Memo.pdf", "application/pdf"),
    "quality": ("Quality audit", "data-quality.json", "application/json"),
    "answers": ("Answers and SQL", "business-answers.csv", "text/csv"),
    "judgment": ("AI judgment", "AI-Judgment.md", "text/markdown"),
}


class Grid(BaseModel):
    headers: list[str]
    rows: list[list[str]]


class Quality(BaseModel):
    reconciliation: Grid
    issues: Grid
    checksums: dict[str, str]


class Question(BaseModel):
    number: int
    question: str
    scope: str
    answer: str
    definition: str
    source: str
    sql: str
    result: Grid


class Evidence(BaseModel):
    quality: Quality
    shifts: Grid
    hourly: Grid
    economics_note: str
    questions: list[Question] = Field(min_length=12, max_length=12)


def read_evidence() -> Evidence:
    return Evidence.model_validate_json((SUBMISSION / "evidence.json").read_bytes())


def download_path(key: str) -> Path:
    return SUBMISSION / DOWNLOADS[key][1]
