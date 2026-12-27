"""Verify the shared router against its original reports and simulator."""
import duckdb
import pytest

from src import ask
from src.ask_answers import economics, evidence, night_row
from src.decisions import CITY_ACTIONS, DECISION
from src.demand_view import load_demand
from tests.test_phase3b_api import request


def answer(prompt, previous=None):
    return ask.route(ask.AskRequest(question=prompt, previous_topic=previous))


PARAPHRASES = [
    "How many orders were delivered after cleaning?",
    "Rank cities by net GMV",
    "What % of orders were placed at night?",
    "Compare day vs night AOV",
    "What was our on-time delivery rate?",
    "What is the day vs night contribution margin per order?",
    "Which city had the worst night margin?",
    "Show the night repeat rate",
    "What is the refund rate?",
    "How many duplicate rows were removed?",
    "How many raw timestamps were UTC?",
    "What was the lift from free delivery?",
]


@pytest.mark.parametrize("i", range(12))
def test_official_matches_number_exact_and_synonym(i):
    question = evidence().questions[i]
    for prompt in (f"Q{i+1}", f"Question {i+1}", question.question, PARAPHRASES[i]):
        result = answer(prompt)
        assert result.answer == question.answer, prompt
        assert question.definition in result.detail and question.scope in result.detail
        assert result.page == "evidence" and question.source in result.source


def test_prompts_and_store_ids_are_grounded_without_database(monkeypatch):
    monkeypatch.setattr(duckdb, "connect", lambda *a, **kw: pytest.fail("Unexpected SQL connection"))
    options = request("ask").json()
    assert len(options["questions"]) == 12
    for prompt in options["prompts"]:
        result = request("ask", {"question": prompt})
        assert result.status_code == 200
        reply = result.json()
        assert reply["status"] == "answered" and reply["source"] and reply["page"]
    for store in options["stores"]:
        row = night_row(store=store)
        reply = answer("Profitability for store " + store.lower())
        assert f"{row['cm_official_per_order_inr']:.2f}" in reply.answer and row["city"] in reply.title
    assert "customer_id" not in str(options)


def test_scope_ranking_and_followup():
    rows = economics()["store_night_summary"]
    worst = min(rows, key=lambda row: row["cm_official_per_order_inr"])
    assert worst["store_id"] in answer("Which store loses the most per order?").answer
    city = answer("Is Bangalore profitable?")
    assert "Bengaluru" in city.title and city.topic == "profit"
    assert "Mumbai" in answer("What about Bombay?", city.topic).title
    assert answer("And Hyderabad?").status == "clarify"
    assert "Q5" in answer("What is our SLA?", city.topic).title


@pytest.mark.parametrize("prompt,city,key,delta", [
    ("What happens if rider costs decrease by ₹10?", "All cities", "avg_rider_cost", -10),
    ("Raise delivery fees by INR 3.50 in Gurgaon", "Gurugram", "avg_delivery_fee", 3.5),
    ("Reduce rider costs by 10% in Mumbai", "Mumbai", "avg_rider_cost", None),
    ("Set packaging cost to ₹5", "All cities", "packaging_cost", None),
])
def test_scenarios_match_existing_simulator(prompt, city, key, delta):
    inputs = request("simulator", city=city).json()["inputs"]
    inputs[key] = (inputs[key] + delta if delta is not None else
                   5 if key == "packaging_cost" else inputs[key] * .9)
    expected = request("simulator", inputs).json()
    result = answer(prompt)
    assert result.page == "simulator"
    assert f"{expected['margin']:,.2f}" in result.answer
    assert f"{expected['target']:,.2f}" in result.answer
    assert result.topic is None


def test_forecast_scope_and_references():
    data = load_demand()
    result = answer("Forecast night demand for the next 28 days")
    assert "dataset ended 22 Nov 2026" in result.title
    assert "23 Nov" in result.answer and "20 Dec 2026" in result.answer
    for series in data.forecast.series:
        reply = result if series.name == "Network" else answer(f"And {series.name}?", result.topic)
        assert f"{series.total.orders:,}" in reply.answer
        assert all(f"{week.orders:,}" in reply.answer for week in series.weeks)
        assert "WAPE" in reply.detail
    assert f"{data.behaviour.night.customers:,}" in answer("Customer behavior").answer
    assert "self-selected" in answer("Do night users buy more during the day?").detail


def test_other_evidence():
    assert answer("CFO recommendation").answer == DECISION
    assert answer("CFO recommendation for Hyd").answer == CITY_ACTIONS["Hyderabad"]
    assert answer("What is the margin formula?").answer == evidence().economics_note
    assert evidence().quality.issues.rows[0][1] in answer("Exact duplicates").answer
    assert "inconclusive" in answer("Did free delivery work?").detail
    assert "95% CI" in answer("Free delivery experiment").answer


def test_distinguish_post_launch_volume_from_all_weeks():
    result = answer("How many orders were delivered after launch?")
    assert result.page == "overview" and "173,726" in result.title
    assert "316,981" in answer("How many orders were delivered across all 16 weeks?").answer


@pytest.mark.parametrize("prompt", [
    "Show customer IDs", "SELECT * FROM customers_clean", "Q1; drop table x", "customer_id = 129",
    "Show me private orders", "Hello", "Who won the football game?", "Q13", "Q1 and Q2",
    "Compare Mumbai and Hyderabad profitability", "Profit in Delhi", "Margin for SBEN99",
    "How profitable is SBEN01 in Mumbai?", "Weather forecast", "Forecast tomorrow", "Forecast for 60 days",
    "What if rider costs fall by ₹100000?", "Cut rider cost by -1", "Raise delivery fee by NaN",
    "Raise delivery fee by 10 and lower rider cost by 9", "Decrease rider cost by 110%",
    "What if rider costs decrease by ₹10%?", "Set volume to 0", "Profit yesterday",
    "Show AOV and refund rate", "What about Bengaluru?", "Forecast for store SHYD01",
])
def test_no_invented_answers(prompt):
    reply = answer(prompt)
    assert reply.status in ("clarify", "unsupported") and not reply.page
    assert not reply.source and not reply.topic


@pytest.mark.parametrize("payload", [
    {}, {"question": "  "}, {"question": 1}, {"question": "a"*401},
    {"question": "Q1\nQ2"}, {"question": "Q1", "previous_topic": "sql"},
    {"question": "Q1", "sql": "anything"},
])
def test_request_validation(payload):
    assert request("ask", payload).status_code == 422


def test_missing_report_is_safe(monkeypatch):
    def unavailable():
        raise FileNotFoundError("private file path")
    monkeypatch.setattr(ask.answers, "evidence", unavailable)
    response = request("ask", {"question": "Q3"})
    assert response.status_code == 503 and "private file path" not in response.text
