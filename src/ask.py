"""Bounded, deterministic question grammar shared by the API and Streamlit."""
import re
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src import ask_answers as answers
from src.ask_answers import Reply, Topic, clarify, unsupported
from src.config import CANONICAL_CITY_MAP
from src.experiment_view import ReportUnavailable


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    question: str = Field(min_length=1, max_length=400)
    previous_topic: Topic | None = None

    @field_validator("question")
    @classmethod
    def plain_text(cls, value):
        if any(unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in value):
            raise ValueError("Use a single line of plain text.")
        return value


class Suggestions(BaseModel):
    prompts: list[str]
    questions: list[str]
    stores: list[str]


def suggestions():
    return Suggestions(
        prompts=["Which city has the best night margin?", "Which store loses the most per order?",
                 "Compare day and night performance", "Did free delivery work?",
                 "Do night users order more during the day too?", "Forecast the next four weeks",
                 "What happens if rider costs decrease by ₹10?", "What does the CFO recommend?",
                 "How was the data cleaned?"],
        questions=[q.question for q in answers.evidence().questions],
        stores=sorted(r["store_id"] for r in answers.economics()["store_night_summary"]),
    )


class SnapshotUnavailable(Exception):
    pass


def safe_read(fn, *args):
    try:
        return fn(*args)
    except (OSError, ValueError, KeyError, StopIteration, IndexError, TypeError, ReportUnavailable):
        raise SnapshotUnavailable("The verified source is unavailable. Restore the report and retry.") from None


def normalize(text):
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


# Only one named parameter may change. The rest stay at their observed release values.
FIELDS = {
    r"(?:rider|courier) (?:costs?|fees?|pay)": ("avg_rider_cost", "Rider cost per order"),
    r"delivery (?:fees?|charges?)": ("avg_delivery_fee", "Delivery fee per order"),
    r"packaging(?: costs?)?": ("packaging_cost", "Packaging per order"),
    r"(?:average |avg )?(?:discounts?)": ("avg_discount", "Discount per order"),
    r"(?:aov|(?:average |avg )?(?:basket|order) (?:value|size))": ("avg_gmv", "Average order value"),
    r"(?:fixed|overnight) (?:store )?(?:night )?costs?": ("fixed_store_night_cost", "Fixed cost per store-night"),
    r"(?:volume|orders? per store night|orders? per shift)": ("orders_per_store_night", "Orders per store-night"),
}
DOWN = r"decrease[ds]?|reduce[ds]?|drop(?:s|ped)?|fall[s]?|fell|cut|lower(?:ed)?|decline[ds]?|go down"
UP = r"increase[ds]?|raise[ds]?|rise[s]?|rose|grow[s]?|grew|go up|boost|add"
CHANGE = rf"{DOWN}|{UP}|set|becomes?|is|are|at"
SCENARIO_HELP = "Change one input at a time. Try ‘Decrease rider costs by ₹10’ or ‘Set delivery fee to ₹25’."


def parse_change(text):
    text = re.sub(r"^(?:what (?:would happen|happens?|changes?) if|what if|if|simulate|model|what happens when) ", "", text)
    text = re.sub(r"^(?:we |i )", "", text)
    text = re.sub(r"\b(?:the|our|a|please|per order)\b", " ", text)
    text = " ".join(text.replace("store-night", "store night").split())
    amount = r"(?P<money>₹|rs\.?|inr)?\s*(?P<n>\d{1,9}(?:\.\d{1,2})?)\s*(?P<unit>%|percent|rupees?|inr)?"
    for field, (key, name) in FIELDS.items():
        for prefix in (rf"(?:{field}) (?P<op>{CHANGE})", rf"(?P<op>{CHANGE}) (?:{field})"):
            m = re.fullmatch(prefix + r" (?:(?P<mode>by|to) )?" + amount, text)
            if not m:
                continue
            op, mode = m["op"], m["mode"]
            percent = m["unit"] in ("%", "percent")
            if (m["money"] and m["unit"]) or (key == "orders_per_store_night" and
                    (m["money"] or m["unit"] and not percent)):
                return None
            direction = "down" if re.fullmatch(DOWN, op) else "up" if re.fullmatch(UP, op) else "set"
            if direction == "set" and mode == "by":
                return None
            if mode == "to":
                direction = "set"
            return key, name, direction, float(m["n"]), percent
    return None


AUDIT = {
    "Exact copies": r"exact (?:duplicates?|copies)",
    "Disguised copies": r"(?:hidden|disguised) (?:duplicates?|copies)",
    "City variants": r"city (?:names?|spelling|variants?|normalization)",
    "Time boundaries": r"boundar(?:y|ies)|date shifts?",
    "Mixed clocks": r"mixed clocks|time ?zones?|convert(?:ed)? utc",
    "Test activity": r"test (?:orders?|rows?|activity)",
    "Negative refunds": r"negative (?:refunds?|gmv)",
    "Refund timing": r"refund (?:matching|timing|parents?|tail)|orphan refunds?",
    "Cancellations": r"cancel(?:led|ed|lations?)",
    "Shift coverage": r"zero order nights?|store night coverage|empty shifts?",
    "Raw integrity": r"(?:file|raw|data) integrity|checksums?|sha 256",
}

# A location or time qualifier must never silently disappear into a network result.
SCOPE_WORDS = set("""
a about accuracy across action actions adjusted advice advise advises after all an analysis and any
are area as at average backtest baseline be because before best better between biggest blanket
bottom break breakeven business by calculate calculated can cancel cfo charges cities city close cm
compare compares comparing comparison confidence continue contribution cost costs cover current data
dataset day days daytime decision delivered deliveries delivery demand did difference different do
does doing drive drivers during each earn earnings economics end estimate estimated estimates even
expand expansion expected experiment explain fall fare fee fees figures find fixed for forecast
forecasted forecasting forecasts four free from get give gmv gross had has have high higher highest
hit how identify if in insight insights interval intervals is it its keep launch least location lose
loses losing loss losses lossmaking low lower lowest made mae make makes making many margin margins
me memo metrics model money month more most much need needed negative net network networkwide new
next night nights number of offer offered offering on one open opening operating order orders our
out overall paid pause per perform performance performing period plan please positive post predict
predicted prediction predictions prices pricing profit profitability profitable profits projection
projections proposal range rank ranked ranking reach reaches recommend recommendation
recommendations recommends refund refunds report request required result results returns revenue
rider roll rolls run sales say says scheduled see sell sensitivity service share shift shifts should
show shutdown since so stop store stores strategy strongest suggest suggested target tell test than
that the their this threshold time to top total trial uncertainty under unit unprofitable until
upcoming us variable versus volume vs waive waived waiver wape was we weakest week weeks well were
what when where which who why will with worst would you
""".split())


def route(req: AskRequest) -> Reply:
    raw = unicodedata.normalize("NFKC", req.question).casefold().strip().rstrip("?! ").removesuffix(".")
    raw = re.sub(r"['’]s\b", "", raw)
    text = normalize(raw)
    questions = answers.evidence().questions

    def q(n):
        return answers.official(questions[n-1])

    for item in questions:
        if text in {normalize(item.question), f"q{item.number} {normalize(item.question)}"}:
            return answers.official(item)

    if re.search(r"[;<>{}\x60]|--|/\*|://|@|\b(sql|select|insert|delete|update|drop table|truncate|execute|union|pragma|attach|copy|password|secrets?|emails?|phone|addresses?|personal|private|pii|raw data|individual|names of)\b|(?:customer|user|rider)[ _-]?(?:id|\d)|\bc[_-]?\d", raw):
        return unsupported("Only aggregate business questions are supported. I cannot access private records or run queries.")

    direct = re.fullmatch(r"(?:(?:please|show|give|me|answer|explain|official|business|methodology|what|is|the|to|for) )*(?:q|question) ?(\d{1,3})", text)
    if direct and 1 <= int(direct[1]) <= len(questions):
        return q(int(direct[1]))
    if re.search(r"\b(?:q|question) ?\d+", text):
        return clarify("Ask for one official answer at a time, from Q1 to Q12, without additional filters.")

    city_names = {CANONICAL_CITY_MAP[w] for w in text.split() if w in CANONICAL_CITY_MAP}
    codes = re.findall(r"\bs[a-z]{3}\d{2}\b", text)
    if len(city_names) > 1 or len(codes) > 1:
        return clarify("Choose one city or store, or ask for the city or store ranking.")
    city = next(iter(city_names), None)
    store = codes[0].upper() if codes else None
    if store:
        row = next((r for r in answers.economics()["store_night_summary"] if r["store_id"] == store), None)
        if not row or city and city != row["city"]:
            return clarify("Check the store ID and city against the night store list.")
    raw = re.sub(r"\b(?:" + "|".join(CANONICAL_CITY_MAP) + r"|s[a-z]{3}\d{2})\b", " ", raw)
    raw = " ".join(raw.split())
    if city or store:
        raw = re.sub(r"^(?:in|for) | (?:in|for)$", "", raw).strip(" ,")
    text = normalize(raw.replace("%", " percent "))
    words = set(text.split())

    def has(pattern):
        return bool(re.search(r"\b(?:" + pattern + r")\b", text))

    if (city or store) and text in {"", "what about", "how about", "and", "what about store"}:
        if not req.previous_topic:
            return clarify("Which measure do you want for this location, night margin, break-even or forecast?")
        text = req.previous_topic
        words = {text}

    if has(r"today|tonight|yesterday|tomorrow|this (?:week|month|year)|last (?:week|month|year)|current (?:date|week|year|month)|live|real time"):
        return unsupported("I only cover the dataset observation window and the four weeks immediately after it.")

    if has(r"what if|simulate|scenario") or (
        has(r"rider|courier|fees?|packaging|aov|basket|discount|volume|costs?|shift|per store night")
        and (has(DOWN + "|" + UP + "|set") or re.search(r"\d|₹", raw))
    ):
        if store:
            return clarify("The simulator supports the network or one city. Remove the store filter.")
        change = parse_change(raw)
        return answers.scenario(city, change) if change else clarify(SCENARIO_HELP)

    forecast = has(r"forecast\w*|predict\w*|projections?|backtest\w*|wape|mae|next (?:four|4|28|month)|future demand")
    breakeven = has(r"break ?even|cover fixed costs?")
    recommend = has(r"cfo|recommen\w*|expand|expansion|next experiment|should we|business decision")
    profit = has(r"profit\w*|unprofitable|contribution|margins?|cm|los\w*|makes? money|refund adjusted|refund sensitivity")
    experiment = has(r"experiment\w*|free delivery|fee waiver|control group|treatment|assigned users?|itt|intention to treat|holm|p value|novelty")
    behaviour = has(r"behaviou?r|daytime (?:purchas\w*|frequency)|difference in differences|cohorts?|did night users|daytime orders per customer") or (
        has(r"night (?:users?|customers?|buyers?|shoppers?)") and has(r"day|daytime|also|more"))

    if has("and|also") and sum([forecast, breakeven, behaviour, experiment, profit]) > 1:
        return clarify("Please ask about one topic at a time.")
    if forecast:
        if store or has("stores?") or breakeven or profit or experiment or behaviour or recommend:
            return clarify("Forecasts cover delivered night orders for the network or one city. Ask about one topic at a time.")
        rest = re.sub(r"\b(?:4 weeks?|28 days?)\b", "", text)
        if set(rest.split()) - SCOPE_WORDS - {"future", "backtesting"} or has("daytime|day orders|revenue|gmv|sales|fees?|rider|price|two|one week|last week|costs?|refunds?"):
            return unsupported("I can forecast night deliveries for the four weeks after the dataset ends, for the network or one supported city.")
        return answers.forecast(city)

    if re.search(r"\d", re.sub(r"\b(?:16 weeks|2 or more|sha 256)\b", "", text)):
        return clarify("I could not validate that number, date or store ID. Try an official question or one scenario change.")

    if has(r"january|february|march|april|in may|june|july|august|september|october|november|december|last year|ytd|yesterday|weekends?|weekdays?"):
        return unsupported("I cannot filter by that period. Use Overview for custom post-launch dates.")
    if re.search(r"\b(?:in|for) ([a-z]+)$", text) and text.split()[-1] not in SCOPE_WORDS | {"aov","customers","users","refunds","duplicates","utc","ist","data","quality","gmv","launch"}:
        return clarify("I could not verify that scope. Try a supported city, store or an unfiltered question.")
    if recommend:
        if store or words - SCOPE_WORDS or breakeven or behaviour:
            return clarify("Ask for the CFO recommendation across the network or in one supported city.")
        return answers.recommend(city)

    if breakeven:
        if store or words - SCOPE_WORDS or has("day|daytime|refund|refunds") or experiment:
            return clarify("Ask for official night break-even for the network or one city.")
        return answers.scenario(city)

    if behaviour:
        if city or store or experiment or profit:
            return clarify("The daytime comparison is available across all cities and experiment groups together.")
        return answers.behaviour()

    if experiment:
        if city or store or has(r"stores?|cities|city|by week"):
            return clarify("I can report the experiment for the full assigned population only.")
        if has("lift|assigned users?|control group") and not has("contribution|profit|significant|interval|holm"):
            return q(12)
        return answers.experiment()

    if not city and not store:
        if has("how many|count|number") and has("users?|customers?") and has("night") and not has("repeat|twice|more|2"):
            b = answers.load_demand().behaviour
            return Reply(title="Night customers", answer=f"{b.night.customers:,} customers placed at least one delivered night order after launch.",
                         page="demand", source="Demand Insights · Customer Behaviour")
        for issue, pattern in AUDIT.items():
            if has(pattern):
                return answers.audit(issue)
        if has(r"data quality|audit|cleaning process|clean(?:ed)? (?:the )?data|data cleaned|raw rows|reconcil\w*") and not has("duplicates?|utc|timestamps?"):
            return answers.audit()
        if has("methodology|formula|how (?:do you |is |was )?(?:calculat|comput|defin)\\w*") and (profit or has("methodology|cost sheet")):
            return Reply(title="Contribution methodology", answer=answers.evidence().economics_note,
                         source="Evidence Centre · Unit economics", page="evidence")

    stores = has("stores?") and not has("store nights?")
    worst = has("worst|least|lowest|weakest|bottom|most negative|biggest loss|(?:loses?|losing) the most|most unprofitable")
    best = has("best|highest|strongest|top|most profitable|most profit|makes? the most")
    rank = "worst" if worst else "best" if best else None
    if worst and best:
        return clarify("Choose the best or worst performer, or ask for a full ranking.")
    if profit and (words - SCOPE_WORDS or has("before|day only|night only before")):
        return clarify("I can compare post-launch night margins across Bengaluru, Gurugram, Hyderabad and Mumbai or a listed store.")
    if city or store or stores or (profit and has("city|cities|rank|ranking|refund|refunds|variable|total|network|why")):
        if not (profit or rank) or words - SCOPE_WORDS or has("day|daytime|before|revenue|gmv") or (store and rank):
            return clarify("For location comparisons, ask for night contribution by city or use a listed store ID.")
        if worst and not (city or stores or store or has("total")) and has("city") and profit:
            return q(7)
        if rank and not (has("city|cities") or stores or store):
            return clarify("Do you want to rank cities or stores?")
        return answers.profitability(city, store, rank, stores, has("cities|city") and not city, has("total"))

    if has("how many|count|number|total") and has("orders?|deliveries") and not has("duplicate|repeat|utc|refund|cancelled|users?|customers?|rate|average|time|profit|margin"):
        if has("before launch|pre launch"):
            return unsupported("For order totals I can show all 16 weeks or the post-launch window.")
        if has("since launch|after launch|post launch") and not has("day|night|daytime"):
            return answers.comparison()
        if has("day|daytime") and not has("night"):
            return answers.comparison()
    matches = [
        (1, has("delivered orders?|orders? delivered|deliveries|orders? after cleaning|orders? were delivered") and not has("night|since launch|day|on time|refund|late|average")),
        (2, has("net gmv|net merchandise value|gmv by city|gmv ranking")),
        (3, has("night") and has("share|fraction|portion|proportion|percent|percentage|how many") and not has("repeat|refund|time|customers?|users?|rate|average")),
        (4, has("aov|average order value|average basket|avg order value|basket size")),
        (5, has("on time|punctuality|sla|within (?:the )?promised|delivery reliability")),
        (6, profit),
        (7, worst and has("city")),
        (8, has("repeat|retention|reorder|twice|2 or more|two or more") and has("night|rate|orders?")),
        (9, has("refunds?|refunded") and has("rates?|percentage|percent|day|night|gmv")),
        (10, has("duplicates?|duplicated|deduplicat\\w*|dupes")),
        (11, has("utc|timestamps?")),
    ]
    hits = [n for n, hit in matches if hit]
    if len(hits) > 1:
        return clarify("I found several measures. Please ask for one at a time.")
    if hits:
        return q(hits[0])
    if has("day|daytime") and has("night") and has("compare|vs|versus|performance|better|difference|orders"):
        return answers.comparison()
    if has("definition of night|what is night|night hours|night window|when is night"):
        return Reply(title="Night definition", answer=questions[2].definition, page="evidence",
                     source="Evidence Centre · Q3")
    if has("performance|how many orders|best|worst|data|revenue|demand|orders|margin|rate"):
        return clarify("Which measure do you need? Try night share, contribution per order or the four-week forecast.")
    return unsupported()
