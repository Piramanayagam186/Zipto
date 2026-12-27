"""Public answer builders. No SQL, model fitting, user history or raw data access."""
import json
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, ConfigDict

from src.config import PROJECT_ROOT
from src.decisions import CITY_ACTIONS, DECISION, NEXT_TEST
from src.demand_view import load_demand
from src.evidence import Question, read_evidence
from src.experiment_view import load_experiment
from src.unit_economics import compute_break_even

Topic = Literal["profit", "forecast", "breakeven", "recommendation"]
Page = Literal["overview", "simulator", "evidence", "experiment", "demand", "memo"]


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["answered", "clarify", "unsupported"] = "answered"
    title: str
    answer: str
    detail: str = ""
    source: str = ""
    page: Page | None = None
    topic: Topic | None = None


def clarify(message: str) -> Reply:
    return Reply(status="clarify", title="A little more detail", answer=message)


def unsupported(message="I can answer questions about Night Owl’s verified aggregates only. Try a suggested question."):
    return Reply(status="unsupported", title="Outside my scope", answer=message)


# One bounded cache per released artifact. Never cache prompts or replies.
evidence = lru_cache(maxsize=1)(read_evidence)


@lru_cache(maxsize=1)
def economics():
    return json.loads((PROJECT_ROOT / "reports" / "unit_economics_report.json").read_bytes())


def night_row(city=None, store=None):
    data = economics()
    if store:
        return next(r for r in data["store_night_summary"] if r["store_id"] == store)
    if city:
        return next(r for r in data["city_night_pnl"] if r["city"] == city)
    return next(r for r in data["overall_pnl"] if r["period_bucket"] == "night")


def official(q: Question):
    return Reply(title=f"Q{q.number} · {q.question}", answer=q.answer,
                 detail=f"{q.scope} · {q.definition}", page="evidence",
                 source=f"Evidence Centre · Q{q.number} · {q.source}")


def audit(issue=None):
    quality = evidence().quality
    if issue:
        name, count, treatment, check = next(r for r in quality.issues.rows if r[0] == issue)
        return Reply(title=name, answer=f"{count} affected. {treatment}", detail=check,
                     source="Data quality · Issue audit", page="evidence")
    rows = quality.reconciliation.rows
    return Reply(title="From raw rows to deliveries",
                 answer=f"{rows[0][2]} rows reconciled to {rows[-1][2]} deliveries.",
                 detail="\n".join(f"{label} ({change}) → {left}" for label, change, left in rows[1:])
                        + "\nCity and time corrections can overlap these rows.",
                 source="Data quality · Row reconciliation", page="evidence")


def profitability(city=None, store=None, rank=None, stores=False, by_city=False, total=False):
    unit = "total_cm_official_inr" if total else "cm_official_per_order_inr"
    basis = "total contribution" if total else "contribution per order"
    if not store and (stores or by_city or (rank and not city)):
        rows = economics()["store_night_summary" if stores else "city_night_pnl"]
        rows = sorted((r for r in rows if not city or r["city"] == city),
                      key=lambda r: r[unit], reverse=rank != "worst")
        if rank:
            rows = rows[:1]
        lines = [f"{r.get('store_id', '')} {r['city']} · ₹{r[unit]:,.2f}".strip() for r in rows]
        return Reply(title=f"Night {basis} · {city or 'All cities'}", answer="\n".join(lines),
                     detail="Post-launch, including scheduled fixed costs. Negative contribution means a loss.",
                     source="Overview · Store and city contribution", page="overview", topic="profit")
    r = night_row(city, store)
    area = f"{store} · {r['city']}" if store else city or "Network"
    return Reply(title=f"{area} · Night profitability",
                 answer=f"₹{r['cm_official_per_order_inr']:,.2f} per order · ₹{r['total_cm_official_inr']:,.2f} total contribution.",
                 detail=f"{r['delivered_orders']:,} deliveries across {r['store_night_records']:,} post-launch store-nights. "
                        f"Variable contribution was ₹{r['variable_cm_official_per_order_inr']:,.2f} per order before fixed costs. "
                        f"Refund-adjusted contribution was ₹{r['cm_refund_adj_per_order_inr']:,.2f} per order.",
                 source="Overview · Official night economics", page="overview", topic="profit")


def comparison():
    total = sum(r["delivered_orders"] for r in economics()["overall_pnl"])
    return Reply(title=f"Day versus night · {total:,} deliveries since launch",
                 answer="\n".join(f"{r['period_bucket'].title()} · {r['delivered_orders']:,} deliveries, "
                                   f"₹{r['aov_gross_gmv_inr']:,.2f} AOV, "
                                   f"₹{r['cm_official_per_order_inr']:,.2f} contribution per order."
                                   for r in economics()["overall_pnl"]),
                 detail=evidence().questions[2].definition,
                 source="Overview · Day and night performance", page="overview")


def scenario(city=None, change=None):
    r = night_row(city)
    assumptions = economics()["breakeven_overall"]["official_cost_sheet"]["assumptions"]
    values = dict(gross_margin_pct=assumptions["m_gross_margin_pct"],
                  avg_gmv=r["aov_gross_gmv_inr"], avg_discount=r["avg_discount_inr"],
                  avg_delivery_fee=r["avg_delivery_fee_inr"], avg_rider_cost=r["avg_rider_cost_inr"],
                  packaging_cost=r["avg_packaging_cost_inr"],
                  fixed_store_night_cost=r["fixed_night_cost_inr"]/r["store_night_records"],
                  orders_per_store_night=r["delivered_orders"]/r["store_night_records"])
    original = r["cm_official_per_order_inr"]
    label = f"Observed volume · {values['orders_per_store_night']:.2f} deliveries per store-night."
    if change:
        key, name, operation, amount, percent = change
        old = values[key]
        if percent and (operation == "set" or (operation == "down" and amount > 100)):
            return clarify("Use a percentage change of at most 100% for reductions, or set a rupee amount.")
        delta = old * amount / 100 if percent else amount
        new = amount if operation == "set" else old + (delta if operation == "up" else -delta)
        if not 0 <= new <= 1e9 or (key == "orders_per_store_night" and new < .000001):
            return clarify("That would make an input invalid. Costs must remain nonnegative and volume must be positive.")
        values[key] = new
        symbol = "" if key == "orders_per_store_night" else "₹"
        label = f"{name} · {symbol}{old:,.2f} → {symbol}{new:,.2f}."
    result = compute_break_even(**values)
    margin = result["current_cm_per_order_inr"]
    target = result["breakeven_orders_per_store_night"]
    threshold = (f"Break-even · {target:,.2f} orders per store-night." if target is not None
                 else "Volume alone cannot cover fixed costs at this variable contribution.")
    return Reply(title=f"{city or 'Network'} · Night break-even",
                 answer=f"{label}\n{threshold}\nContribution per order · ₹{margin:,.2f}"
                        + (f" (from ₹{original:,.2f}, change ₹{margin-original:+,.2f})." if change else "."),
                 detail=f"At this volume, the break-even rider cost is ₹{result['breakeven_rider_cost_inr']:,.2f} "
                        f"and delivery fee is ₹{result['breakeven_delivery_fee_inr']:,.2f}. "
                        "Post-launch official costs, other inputs held fixed. This is a scenario.",
                 page="simulator", source="Simulator · Cost sheet and break-even engine",
                 topic=None if change else "breakeven")


def experiment():
    exp = load_experiment(include_tenure=False)
    orders, _, margin, _, _, _, overall, _ = exp.effects
    novelty = exp.panel.novelty_diagnostics
    return Reply(title="Free delivery · Randomized experiment",
                 answer=f"{evidence().questions[11].answer}\n"
                        f"Night orders per assigned user changed by {orders.difference:+.4f} "
                        f"(95% CI {orders.low:+.4f} to {orders.high:+.4f}). "
                        f"Night variable contribution changed by ₹{margin.difference:+.2f} per assigned user "
                        f"(95% CI ₹{margin.low:.2f} to ₹{margin.high:.2f}).",
                 detail=f"All {exp.split.total_assigned_users:,} assigned customers, including non-buyers. "
                        f"Overall variable contribution was inconclusive after adjustment "
                        f"(₹{overall.difference:+.2f} per user, Holm p = {overall.holm_p:.4f}). "
                        f"Weekly lift faded from {novelty.early_avg_diff_orders_per_user_per_week:.4f} to "
                        f"{novelty.late_avg_diff_orders_per_user_per_week:.4f} orders per user. "
                        "These results cannot establish a lasting habit.",
                 page="experiment", source="Experiment Lab · Assigned users and treatment effects")


def behaviour():
    b = load_demand().behaviour
    return Reply(title="Daytime orders per customer",
                 answer=f"Night users ({b.night.customers:,}) · {b.night.pre.value:.3f} before → {b.night.post.value:.3f} after launch.\n"
                        f"Other customers ({b.other.customers:,}) · {b.other.pre.value:.3f} before → {b.other.post.value:.3f} after launch.\n"
                        f"Post-launch gap {b.post_gap.value:+.3f} (95% CI {b.post_gap.low:.3f} to {b.post_gap.high:.3f}).",
                 detail=f"Descriptive difference-in-differences {b.did.value:+.3f}. Both windows include zero-order users. "
                        "Night users self-selected by placing a delivered night order after launch. "
                        "The comparison cannot establish causation or habit formation.",
                 page="demand", source="Demand Insights · Customer Behaviour")


def forecast(city=None):
    f = load_demand().forecast
    s = next(r for r in f.series if r.name == (city or "Network"))
    score = next(row for row in s.scores if row.model == f.selected)
    end = load_demand().behaviour.end
    weeks = "\n".join(f"Week of {day:%d %b} · {p.orders:,}" for day, p in zip(f.dates[::7], s.weeks))
    return Reply(title=f"{s.name} · Four weeks after the dataset ended {end:%d %b %Y}",
                 answer=f"{f.dates[0]:%d %b} – {f.dates[-1]:%d %b %Y} · {s.total.orders:,} forecast night deliveries "
                        f"(approximate 95% range {s.total.low:,}–{s.total.high:,}).\n{weeks}",
                 detail=f"{f.selected}, selected on network WAPE. {s.name} rolling backtest · "
                        f"daily MAE {score.mae:.2f} orders, WAPE {score.wape_pct:.2f}%. "
                        f"Only {len(s.history)} weeks observed. Future demand can fall outside the interval.",
                 page="demand", source="Demand Insights · Demand Forecast", topic="forecast")


def recommend(city=None):
    row = night_row(city)
    return Reply(title=f"CFO recommendation · {city or 'Network'}",
                 answer=CITY_ACTIONS[city] if city else DECISION,
                 detail=f"Post-launch night contribution · ₹{row['cm_official_per_order_inr']:.2f} per order. "
                        + NEXT_TEST, page="memo", source="CFO memo · Decision and next experiment",
                 topic="recommendation")
