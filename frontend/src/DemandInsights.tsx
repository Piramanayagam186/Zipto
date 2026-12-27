import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { axis, Chart } from "./Charts";
import { Select } from "./Controls";
import { api, dateLabel, dec, type Models, num, Table } from "./shared";
import "./demand.css";

type Forecast = Models["Forecast"];
type Series = Models["DemandSeries"];
type Estimate = Models["Estimate"];
const purple = "#7656b5",
  teal = "#368186";
const signed = (n: number, places = 3) =>
  (n > 0 ? "+" : "") + n.toFixed(places);
const percent = (n: number | null) => (n == null ? "—" : signed(n, 2) + "%");
const ci = (e: Estimate) => e.low.toFixed(3) + " to " + e.high.toFixed(3);
const range = (p: Models["Projection"]) => num(p.low) + " – " + num(p.high);
const periods = ["Before launch", "After launch"];

function Behaviour({ b }: { b: Models["Behaviour"] }) {
  const groups = [b.night, b.other];
  const names = ["Night users", "No night orders"];
  const gaps = [b.pre_gap, b.post_gap];
  return (
    <>
      <div className="demand-grid">
        <section>
          <h2>Do night users order more during the day too?</h2>
          <small>
            Delivered daytime orders per customer · 56 days in each period
          </small>
          <div className="demand-key">
            <span>Night users</span>
            <span>No night orders</span>
          </div>
          <Chart
            heading="Daytime orders per customer before and after launch by night usage"
            options={{
              grid: { top: 26, left: 35, right: 12, bottom: 30 },
              xAxis: {
                ...axis,
                type: "category",
                data: periods,
                splitLine: { show: false },
              },
              yAxis: { ...axis, type: "value", min: 0, splitNumber: 4 },
              series: groups.map((g, i) => ({
                type: "bar",
                barMaxWidth: 72,
                barGap: "15%",
                silent: true,
                data: [g.pre.value, g.post.value],
                itemStyle: {
                  color: i ? teal : purple,
                  borderRadius: [5, 5, 0, 0],
                },
                label: {
                  show: true,
                  position: "top",
                  fontWeight: 600,
                  color: "#392653",
                  formatter: ({ value }: { value: number }) => value.toFixed(3),
                },
              })),
            }}
            tip={(i) => {
              const key = i === 0 ? "pre" : "post";
              return periods[i]
                ? [
                    periods[i],
                    [names[0], b.night[key].value.toFixed(3)],
                    [names[1], b.other[key].value.toFixed(3)],
                    ["Gap", signed(gaps[i].value)],
                  ]
                : undefined;
            }}
          />
          <small>Before 3 Aug – 27 Sep · After 28 Sep – 22 Nov 2026 IST</small>
        </section>
        <section>
          <h2>No clear daytime difference</h2>
          <div className="lead">
            <small>Post-launch gap per customer</small>
            <strong>{signed(b.post_gap.value)} orders</strong>
            <p>
              {percent(b.post_gap_pct)} relative to other customers · 95% CI{" "}
              {ci(b.post_gap)}
            </p>
          </div>
          <div className="stats">
            {groups.map((g, i) => (
              <div key={names[i]}>
                <small>{names[i]}</small>
                <b>{num(g.customers)}</b>
              </div>
            ))}
          </div>
          <p>
            Night users had at least one delivered order between midnight and
            03:59 IST after launch. Everyone else stayed in the comparison
            group.
          </p>
          <p>
            Daytime frequency was nearly identical after launch. Avoid assuming
            extra daytime demand when planning night promotions.
          </p>
          <small>
            Night users self-selected after launch. The comparison cannot
            establish causation or habit formation.
          </small>
        </section>
      </div>
      <section>
        <h2>Change from baseline</h2>
        <small>
          Daytime orders per customer, including zeros · 95% confidence
          intervals in parentheses
        </small>
        <Table
          title="Daytime frequency by cohort"
          heads={[
            "Cohort",
            "Before launch",
            "After launch",
            "Change",
            "Relative change",
          ]}
          rows={groups.map((g, i) => [
            names[i],
            ...[g.pre, g.post, g.change].map((e, j) => (
              <span key={j}>
                {j === 2 ? signed(e.value) : e.value.toFixed(3)}{" "}
                <small>({ci(e)})</small>
              </span>
            )),
            percent(g.change_pct),
          ])}
        />
        <div className="demand-gaps">
          {[...gaps, b.did].map((e, i) => (
            <div key={i}>
              <small>
                {i === 2
                  ? "Descriptive difference-in-differences"
                  : periods[i] + " · gap"}
              </small>
              <b>
                {signed(e.value)}{" "}
                {i < 2 &&
                  "(" + percent(i ? b.post_gap_pct : b.pre_gap_pct) + ")"}
              </b>
              <small>95% CI {ci(e)}</small>
            </div>
          ))}
        </div>
        <small>
          Gap = night users minus customers without night orders. Relative gaps
          divide by the latter group’s mean. Relative changes use each cohort’s
          pre-launch mean.
        </small>
        <details>
          <summary>Customer counts and interval method</summary>
          <p>
            Zero daytime orders before / after launch · Night users{" "}
            {num(b.night.zero_pre)} / {num(b.night.zero_post)} · Others{" "}
            {num(b.other.zero_pre)} / {num(b.other.zero_post)}.
          </p>
          <p>
            Every customer was registered by 3 August. Intervals use
            large-sample customer standard errors. Changes pair each customer’s
            observations. The difference-in-differences subtracts the earlier
            cohort gap from the later one.
          </p>
        </details>
      </section>
    </>
  );
}

function History({ f, s }: { f: Forecast; s: Series }) {
  const dates = [...f.observed_weeks, ...f.dates.filter((_, i) => i % 7 === 0)];
  const blanks = s.history.map(() => null);
  const line = { type: "line", silent: true, symbol: "circle", symbolSize: 7 };
  const band = {
    ...line,
    stack: "prediction",
    symbol: "none",
    lineStyle: { opacity: 0 },
  };
  return (
    <Chart
      heading={
        s.name +
        " weekly night deliveries with forecast and approximate 95% prediction interval"
      }
      options={{
        xAxis: {
          ...axis,
          type: "category",
          data: dates.map(dateLabel),
          boundaryGap: false,
          splitLine: { show: false },
          axisLabel: { ...axis.axisLabel, showMaxLabel: true },
        },
        yAxis: { ...axis, type: "value", scale: true, splitNumber: 4 },
        grid: { left: 48, right: 27, top: 14, bottom: 32 },
        series: [
          { ...band, data: [...blanks, ...s.weeks.map((w) => w.low)] },
          {
            ...band,
            data: [...blanks, ...s.weeks.map((w) => w.high - w.low)],
            areaStyle: { color: teal, opacity: 0.16 },
          },
          {
            ...line,
            color: teal,
            lineStyle: { type: "dashed", width: 3 },
            data: [
              ...blanks.slice(1),
              s.history.at(-1),
              ...s.weeks.map((w) => w.orders),
            ],
          },
          { ...line, color: purple, lineStyle: { width: 3 }, data: s.history },
        ],
      }}
      tip={(i) => {
        if (!dates[i]) return;
        const title = "Week of " + dateLabel(dates[i]);
        const w = s.weeks[i - s.history.length];
        return w
          ? [title, ["Forecast", num(w.orders)], ["95% interval", range(w)]]
          : [title, ["Observed", num(s.history[i])]];
      }}
    />
  );
}

function ForecastPanel({ f }: { f: Forecast }) {
  const [city, setCity] = useState<Series["name"]>("Network");
  const s = f.series.find((row) => row.name === city)!;
  const weeks = s.weeks.map((_, i) => dateLabel(f.dates[i * 7]));
  return (
    <>
      <div className="demand-grid">
        <section>
          <div className="row tools">
            <h2>Weekly night deliveries</h2>
            <Select
              label="Forecast area"
              value={city}
              onChange={setCity}
              options={f.series.map((row) => row.name)}
            />
          </div>
          <div className="demand-key">
            <span>Observed</span>
            <span>Forecast</span>
            <small>Shading · approximate 95% interval</small>
          </div>
          <History s={s} f={f} />
          <small>
            Week starting Monday · Eight observed weeks through 22 Nov 2026 IST
          </small>
        </section>
        <section>
          <div className="lead">
            <small>{city} · 23 Nov – 20 Dec 2026</small>
            <strong>{num(s.total.orders)} orders</strong>
            <p>Approximate 95% prediction interval · {range(s.total)}</p>
          </div>
          <Table
            title="Weekly night forecast"
            heads={["Week of", "Forecast", "95% interval"]}
            rows={s.weeks.map((w, i) => [weeks[i], num(w.orders), range(w)])}
          />
          <small>
            Only eight weeks of history. Allow for shifts in promotions, pricing
            and store coverage when staffing.
          </small>
        </section>
      </div>
      <section>
        <h2>City and network totals</h2>
        <Table
          title="City and network forecasts"
          heads={["Area", ...weeks, "28 days", "95% interval"]}
          rows={f.series.map((row) => [
            row.name,
            ...row.weeks.map((w) => num(w.orders)),
            <b>{num(row.total.orders)}</b>,
            range(row.total),
          ])}
        />
        <small>
          City forecasts sum to the network each day. Intervals are estimated
          separately and do not add up.
        </small>
        <details>
          <summary>Daily forecast for all 28 nights</summary>
          <Table
            title="Daily forecasts"
            heads={["Date", ...f.series.map((r) => r.name)]}
            rows={f.dates.map((date, i) => [
              dateLabel(date),
              ...f.series.map((r) => num(r.daily[i])),
            ])}
          />
        </details>
      </section>
      <section>
        <h2>Forecast backtest · {city}</h2>
        <p>
          <b>{f.selected}</b> achieved the lowest daily network WAPE. We use the
          same model in every city, even where a local baseline scored better.
        </p>
        <Table
          title="Rolling backtest"
          heads={[
            "Model",
            "Daily MAE",
            "Daily WAPE",
            "Weekly MAE",
            "Weekly WAPE",
          ]}
          rows={s.scores.map((score) => [
            score.model === f.selected ? (
              <b>{score.model} · selected</b>
            ) : (
              score.model
            ),
            dec(score.mae),
            dec(score.wape_pct) + "%",
            dec(score.weekly_mae),
            dec(score.weekly_wape_pct) + "%",
          ])}
        />
        <small>
          MAE is the average absolute error in orders. WAPE divides summed
          absolute errors by summed actual orders. Lower is better.
        </small>
        <details>
          <summary>Rolling cutoffs and prediction intervals</summary>
          <p>
            Each model was refit at five cutoffs (
            {f.cutoffs.map(dateLabel).join(", ")}) and predicted up to four
            weeks ahead. The {f.scored_days} scored daily predictions overlap.
            Only two cutoffs support the full horizon.
          </p>
          <p>
            Baselines repeat the last week or average the last three matching
            weekdays. The selected model combines weekday means and a
            regularized weekly trend. Scores use unrounded forecasts.
          </p>
          <p>
            Approximate 95% prediction intervals use weekly residual variation
            and a Student t multiplier. They assume independent, stable errors
            and omit model selection and trend bias. Actual demand may fall
            outside the range.
          </p>
        </details>
      </section>
    </>
  );
}

const tabs = ["Customer Behaviour", "Demand Forecast"];
export default function DemandInsights() {
  const [tab, setTab] = useState(0);
  const q = useQuery({
    queryKey: ["demand", tab],
    queryFn: async ({ signal }) =>
      tab === 0
        ? {
            behaviour: await api<Models["Behaviour"]>(
              "demand/behaviour",
              signal,
            ),
          }
        : { forecast: await api<Forecast>("demand/forecast", signal) },
    staleTime: Infinity,
  });
  return (
    <main className="demand">
      <div className="row">
        <h1>Demand Insights</h1>
        <div className="switch" role="tablist" aria-label="Demand insights">
          {tabs.map((name, i) => (
            <button
              key={name}
              role="tab"
              id={"demand-tab-" + i}
              aria-controls="demand-panel"
              aria-selected={tab === i}
              aria-pressed={tab === i}
              tabIndex={tab === i ? 0 : -1}
              onClick={() => setTab(i)}
              onKeyDown={(e) => {
                if (["ArrowLeft", "ArrowRight"].includes(e.key)) {
                  e.preventDefault();
                  setTab(1 - i);
                  document.getElementById("demand-tab-" + (1 - i))?.focus();
                }
              }}
            >
              {name}
            </button>
          ))}
        </div>
      </div>
      <div
        id="demand-panel"
        role="tabpanel"
        aria-labelledby={"demand-tab-" + tab}
      >
        {q.isPending ? (
          <p role="status">Loading demand insights…</p>
        ) : q.isError ? (
          <section role="alert">
            {q.error.message}
            <button onClick={() => q.refetch()}>Retry</button>
          </section>
        ) : q.data.behaviour ? (
          <Behaviour b={q.data.behaviour} />
        ) : (
          <ForecastPanel f={q.data.forecast} />
        )}
      </div>
    </main>
  );
}
