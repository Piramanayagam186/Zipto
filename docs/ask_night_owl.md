# Ask Night Owl

Open **Ask Night Owl** from either dashboard. The assistant matches short English questions against a fixed set of rules, synonyms and validated parameters. It returns evidence links, requests clarification or explains its limits. The current Overview filters do not apply. Ask one question per turn.

| Try asking | Evidence and scope |
| --- | --- |
| Q6 · How does night contribution compare with day? | Enter `Q6` or select the full question. The [official snapshot](../submission/evidence.json) supplies all 12 answers, definitions, scopes and SQL filenames. |
| Which store loses the most per order? | [Unit economics](../reports/unit_economics_report.json) ranks post-launch night locations by contribution per order. Specify total contribution to change the ranking measure. |
| Is Bangalore profitable? | City aliases use the shared canonical map. Use the night store list for specific store IDs. |
| Did free delivery work? | [Experiment Lab](../reports/experiment_report.json) covers all assigned users and the adjusted overall effect. |
| Do night users order more during the day too? | [Customer Behaviour](demand_insights.md) includes zero orders and a descriptive cohort comparison. |
| Forecast night demand for Mumbai | [Demand Forecast](../reports/demand_insights.json) covers the four weeks immediately after the dataset ended on 22 November 2026. Intervals are approximate. |
| What does the CFO recommend? | [CFO memo](../submission/CFO-Memo.pdf) and the same recommendation text used by the memo writer. |
| How was the data cleaned? | [Quality audit](../submission/data-quality.json), row reconciliation and individual issues. Ask for the margin formula to see the cost methodology. |

## Scenario grammar

Try “What happens if rider costs decrease by ₹10?”, “Raise delivery fees by 5% in Mumbai”, “Set packaging cost to ₹5” or “Set orders per store-night to 50”. Change one of rider cost, delivery fee, packaging, discount, average order value, fixed night cost or volume. Use a nonnegative amount with up to two decimal places. A percentage describes a relative change. Volume must remain positive. Amounts are in INR except order counts and percentages.

The [existing cost engine](../src/unit_economics.py) recomputes contribution and break-even with all other inputs held fixed. Scenarios use the full post-launch network or one city. They do not predict customers’ responses to pricing. Use the Simulator for multiple changes.

## Session and API

React keeps the last 20 exchanges in memory until refresh or **Clear chat**. Streamlit uses session state with the same limit. A follow-up like “What about Mumbai?” can carry forward a profitability, baseline break-even, forecast or CFO topic. Scenarios start fresh. The API accepts no conversation transcript, SQL, arbitrary paths or database filters.

* `GET /api/ask` lists suggested prompts, the official questions and public night-store IDs.
* `POST /api/ask` accepts a JSON body such as `{"question":"Forecast night orders in Mumbai"}`. The optional `previous_topic` accepts `profit`, `breakeven`, `forecast` or `recommendation`. Questions are single-line strings of 1–400 characters. Avoid providing private information.
* Replies use `answered`, `clarify` or `unsupported` and include a title and answer. Answered replies include a source label and destination. HTTP 422 indicates invalid input. HTTP 503 indicates a missing or unreadable required snapshot.

The [router](../src/ask.py) and [answer builders](../src/ask_answers.py) read aggregate files and run only bounded calculations. They do not execute SQL, call a language model, rerun forecasting or resample experiments. Only release data is cached. Restart after replacing reports. Custom dates, individual customer details, live forecasts and unrecognized metrics are outside the supported grammar.

Run `python -m pytest -q tests/test_ask.py` and, with both local services running, `npm --prefix frontend test -- ask.spec.ts`. The [root guide](../README.md) covers full regression testing and service startup.
