import { memo, useLayoutEffect, useRef } from "react";
import { init, use, type ECharts, type EChartsCoreOption } from "echarts/core";
import { BarChart, LineChart } from "echarts/charts";
import {
  GridComponent,
  MarkLineComponent,
  MarkPointComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { num, dec, money, share, type Data, type Models } from "./shared";
use([
  BarChart,
  LineChart,
  GridComponent,
  MarkLineComponent,
  MarkPointComponent,
  CanvasRenderer,
]);
// Canvas paint values come from the same tokens as the surrounding interface.
const theme = getComputedStyle(document.documentElement);
const colorToken = (name: string) => theme.getPropertyValue("--" + name).trim();
const purple = colorToken("purple"),
  day = colorToken("day"),
  ink = colorToken("ink"),
  green = colorToken("gain"),
  red = colorToken("loss"),
  action = colorToken("action");
export const axis = {
  axisTick: { show: false },
  axisLabel: { color: "#60576e", hideOverlap: true },
  axisLine: { lineStyle: { color: "#afa5be" } },
  splitLine: { lineStyle: { color: "#eeeaf3" } },
};
const valueAxis = {
  ...axis,
  type: "value",
  splitNumber: 4,
  axisLabel: { ...axis.axisLabel, formatter: num },
};
const zero = {
  silent: true,
  symbol: "none",
  label: { show: false },
  lineStyle: { color: "#726686", type: "solid", width: 1.5 },
};
type Tip = [string, ...[string, string][]];
type Plot = {
  options: EChartsCoreOption;
  heading: string;
  tip: (x: number, y: number) => Tip | undefined;
};
export function Chart({ options, heading, tip }: Plot) {
  const el = useRef<HTMLDivElement>(null),
    instance = useRef<ECharts | null>(null);
  useLayoutEffect(() => {
    const node = el.current!,
      chart = init(node);
    instance.current = chart;
    const observer = new ResizeObserver(() => {
      if (node.clientWidth) chart.resize();
    });
    observer.observe(node);
    return () => {
      observer.disconnect();
      chart.dispose();
    };
  }, []);
  useLayoutEffect(() => {
    const chart = instance.current!,
      node = el.current!;
    chart.setOption(
      {
        animation: false,
        textStyle: { fontFamily: "Segoe UI, sans-serif" },
        grid: {
          top: 14,
          bottom: 32,
          left: 54,
          right: 18,
          outerBoundsMode: "none",
        },
        ...options,
      },
      true,
    );
    const box = document.createElement("div");
    box.className = "tooltip";
    box.hidden = true;
    box.role = "tooltip";
    document.body.append(box);
    let previous = "";
    function hide() {
      box.hidden = true;
    }
    function move(e: PointerEvent) {
      const rect = node.getBoundingClientRect(),
        point = [e.clientX - rect.left, e.clientY - rect.top];
      if (!chart.containPixel({ gridIndex: 0 }, point)) return hide();
      const [x, y] = chart.convertFromPixel(
        { gridIndex: 0 },
        point,
      ) as number[];
      const info = tip(x, y);
      if (!info) return hide();
      const [title, ...rows] = info;
      if (previous !== title) {
        previous = title;
        const h = document.createElement("b");
        h.textContent = title;
        box.replaceChildren(h);
        for (const [key, value] of rows) {
          const line = document.createElement("div"),
            strong = document.createElement("strong");
          line.textContent = key;
          strong.textContent = value;
          line.append(strong);
          box.append(line);
        }
      }
      box.hidden = false;
      const place = (p: number, length: number, size: number) =>
        Math.max(
          6,
          Math.min(
            size - length - 6,
            p + length + 16 < size ? p + 12 : p - length - 12,
          ),
        );
      box.style.transform =
        "translate3d(" +
        place(e.clientX, box.offsetWidth, innerWidth) +
        "px," +
        place(e.clientY, box.offsetHeight, innerHeight) +
        "px,0)";
    }
    function leave(e: PointerEvent) {
      if (e.pointerType !== "touch") hide();
    }
    function outside(e: PointerEvent) {
      if (!node.contains(e.target as Node)) hide();
    }
    node.addEventListener("pointermove", move);
    node.addEventListener("pointerdown", move);
    node.addEventListener("pointerleave", leave);
    document.addEventListener("pointerdown", outside);
    window.addEventListener("scroll", hide, true);
    window.addEventListener("resize", hide);
    return () => {
      node.removeEventListener("pointermove", move);
      node.removeEventListener("pointerdown", move);
      node.removeEventListener("pointerleave", leave);
      document.removeEventListener("pointerdown", outside);
      window.removeEventListener("scroll", hide, true);
      window.removeEventListener("resize", hide);
      box.remove();
    };
  }, [options, tip]);
  return <div role="img" aria-label={heading} className="chart" ref={el} />;
}

export const ExperimentPlot = memo(function ExperimentPlot({
  weeks,
}: {
  weeks: Models["ExperimentWeek"][];
}) {
  // Stack the width on the lower bound even when that bound goes below zero.
  const band = {
    type: "line",
    stack: "interval",
    stackStrategy: "all",
    silent: true,
    symbol: "none",
    lineStyle: { opacity: 0 },
  };
  return (
    <Chart
      heading="Weekly difference in delivered night orders per assigned user with 95% confidence band"
      options={{
        xAxis: {
          ...axis,
          type: "category",
          data: weeks.map((w) => "W" + w.exp_week),
          boundaryGap: false,
          axisLine: { show: false },
          splitLine: { show: false },
          axisLabel: { ...axis.axisLabel, interval: 0 },
        },
        yAxis: { ...valueAxis, axisLabel: axis.axisLabel },
        series: [
          { ...band, data: weeks.map((w) => w.boot_diff_ci_low) },
          {
            ...band,
            data: weeks.map((w) => w.boot_diff_ci_high - w.boot_diff_ci_low),
            areaStyle: { color: purple, opacity: 0.18 },
          },
          {
            type: "line",
            color: purple,
            silent: true,
            symbol: "circle",
            symbolSize: 8,
            lineStyle: { width: 3 },
            data: weeks.map((w) => w.abs_diff_orders_per_user),
            markLine: { ...zero, data: [{ yAxis: 0 }] },
          },
        ],
      }}
      tip={(i) => {
        const w = weeks[i];
        return (
          w && [
            "Week " + w.exp_week,
            ["Free delivery", w.free_delivery_orders_per_user.toFixed(6)],
            ["Control", w.control_orders_per_user.toFixed(6)],
            ["Difference", w.abs_diff_orders_per_user.toFixed(6)],
            [
              "95% CI",
              w.boot_diff_ci_low.toFixed(6) +
                " to " +
                w.boot_diff_ci_high.toFixed(6),
            ],
            ["Lift", w.lift_pct == null ? "—" : dec(w.lift_pct) + "%"],
          ]
        );
      }}
    />
  );
});

export const CityPlot = memo(function CityPlot({ d }: { d: Data }) {
  const rows = d.cities.filter((c) => c.cm_official_per_order_inr != null);
  if (!rows.length) return <p>No delivered night orders in scope.</p>;
  const names = rows.map((c) => c.city),
    values = rows.map((c) => c.cm_official_per_order_inr!);
  const cat = {
    type: "category",
    inverse: true,
    data: names,
    axisLine: { show: false },
    axisTick: { show: false },
  };
  const color = (v: number) => (v < 0 ? red : green);
  return (
    <Chart
      heading="City contribution in rupees per night order"
      options={{
        grid: {
          top: 2,
          bottom: 32,
          left: 90,
          right: 79,
          outerBoundsMode: "none",
        },
        xAxis: {
          ...valueAxis,
          splitNumber: 3,
          axisLabel: { ...axis.axisLabel, formatter: (n: number) => "₹" + n },
        },
        yAxis: [
          {
            ...cat,
            axisLabel: {
              color: action,
              fontWeight: 650,
              fontSize: 14,
              margin: 12,
            },
          },
          {
            ...cat,
            position: "right",
            axisLabel: {
              formatter: (_: string, i: number) => money(values[i]),
              color: (_: string, i: number) => color(values[i]),
              fontWeight: 600,
              fontSize: 13,
              margin: 10,
            },
          },
        ],
        series: [
          {
            type: "bar",
            silent: true,
            barWidth: "52%",
            barMaxWidth: 36,
            data: values.map((value) => ({
              value,
              itemStyle: {
                color: color(value),
                borderRadius: value < 0 ? [4, 0, 0, 4] : [0, 4, 4, 0],
              },
            })),
            markLine: { ...zero, data: [{ xAxis: 0 }] },
          },
        ],
      }}
      tip={(_, i) => {
        const c = rows[i];
        return (
          c && [
            c.city,
            ["Delivered night orders", num(c.night_orders)],
            [
              d.fixed_cost_applied
                ? "Contribution / order"
                : "Variable / order",
              money(values[i]),
            ],
            [
              d.fixed_cost_applied ? "Total contribution" : "Total variable",
              money(c.total_cm_official_inr),
            ],
          ]
        );
      }}
    />
  );
});
export const Demand = memo(function Demand({
  d,
  mode,
}: {
  d: Data;
  mode: string;
}) {
  const hourly = mode === "Hourly",
    cm = mode === "Contribution",
    ratio = mode === "Night share";
  const hours = d.hourly.filter((h) => h.status !== "Excluded by filters"),
    weeks = d.weekly;
  const labels = hourly
    ? hours.map((h) => h.label.slice(0, 5))
    : weeks.map((w) => w.label);
  const series = hourly
    ? [
        {
          type: "bar",
          data: hours.map((h) => ({
            value: h.orders,
            itemStyle: { color: h.period === "Night" ? purple : day },
          })),
        },
      ]
    : (["night", "day"] as const)
        .filter(
          (k) => d[k] && (k === "night" || (!ratio && mode !== "Night volume")),
        )
        .map((k) => ({
          type: "line",
          symbol: "circle",
          symbolSize: 7,
          lineStyle: { width: 3 },
          color: k === "night" ? purple : day,
          data: weeks.map((w) =>
            ratio
              ? w.night_share == null
                ? null
                : w.night_share * 100
              : cm
                ? w[`${k}_contribution`]
                : w[`${k}_orders`],
          ),
        }));
  if (!labels.length) return <p>No matching records.</p>;
  return (
    <Chart
      heading={hourly ? "Orders by hour IST" : "Weekly " + mode}
      options={{
        grid: {
          left: cm ? 80 : 54,
          right: 12,
          top: 10,
          bottom: 44,
          outerBoundsMode: "none",
        },
        xAxis: {
          ...axis,
          type: "category",
          data: labels,
          axisLabel: {
            ...axis.axisLabel,
            rotate: hourly ? 0 : 22,
            formatter: (s: string, i: number) =>
              hourly
                ? s
                : weeks[i].label.split("–")[0] +
                  (weeks[i].label.split("–")[0].includes(" ")
                    ? ""
                    : " " + s.split(" ").pop()),
          },
        },
        yAxis: valueAxis,
        series: series.map((s) => ({ ...s, silent: true })),
      }}
      tip={(i) => {
        if (hourly) {
          const h = hours[i];
          return (
            h && [
              h.label + " IST · " + h.period,
              ["Delivered orders", num(h.orders)],
              ["Share of selection", share(h.share)],
              ["Coverage", h.status],
            ]
          );
        }
        const w = weeks[i];
        if (!w) return;
        const t: Tip = [w.label + (w.partial ? " · partial week" : "")];
        if (d.night)
          t.push(
            ["Night orders", num(w.night_orders)],
            [
              "Night " + (d.fixed_cost_applied ? "contribution" : "variable"),
              money(w.night_contribution),
            ],
          );
        if (d.day)
          t.push(
            ["Day orders", num(w.day_orders)],
            ["Day contribution", money(w.day_contribution)],
          );
        if (d.day && d.night) t.push(["Night share", share(w.night_share)]);
        return t;
      }}
    />
  );
});
export const Curve = memo(function Curve({
  r,
  n,
  actual,
}: {
  r: Models["Scenario"];
  n: number;
  actual: number;
}) {
  const points = [...new Set([n, actual, r.target])].flatMap((x) => {
    const coord = r.curve.find(([v]) => v === x);
    return coord
      ? [
          {
            coord,
            symbol: x === r.target ? "circle" : "diamond",
            symbolSize: 13,
            itemStyle: { color: x === r.target ? green : x === n ? ink : day },
          },
        ]
      : [];
  });
  return (
    <Chart
      heading="Simulated contribution per order versus orders per store-night"
      options={{
        xAxis: { ...valueAxis, scale: true },
        yAxis: { ...valueAxis, scale: true },
        series: [
          {
            type: "line",
            silent: true,
            color: purple,
            data: r.curve,
            showSymbol: false,
            lineStyle: { width: 3 },
            markLine: { ...zero, data: [{ yAxis: 0 }] },
            markPoint: { data: points },
          },
        ],
      }}
      tip={(x) => {
        const [v, cm] = r.curve.reduce((a, b) =>
          Math.abs(a[0] - x) < Math.abs(b[0] - x) ? a : b,
        );
        return [
          (v === r.target
            ? "Break-even"
            : v === n
              ? "Scenario"
              : v === actual
                ? "Observed volume at scenario costs"
                : "Modeled volume") +
            " · " +
            dec(v),
          ["Orders / store-night", dec(v)],
          ["Contribution / order", money(cm)],
        ];
      }}
    />
  );
});
