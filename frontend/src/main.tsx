import "./style.css";
import {
  lazy,
  Suspense,
  useEffect,
  useLayoutEffect,
  useState,
  useRef,
} from "react";
import { createRoot } from "react-dom/client";
import {
  QueryClient,
  QueryClientProvider,
  keepPreviousData,
  useQuery,
} from "@tanstack/react-query";
import {
  ArrowRight,
  ArrowLeft,
  RotateCcw,
  Activity,
  FlaskConical,
  Files,
  LayoutDashboard,
  ChartNoAxesCombined,
  MessagesSquare,
} from "lucide-react";
import { Owl, installFavicon, Select } from "./Controls";
import {
  api,
  dec,
  dateLabel,
  type Meta,
  type Filters,
  type Data,
} from "./shared";
import { Report } from "./Report";
import type { Turn } from "./AskNightOwl";
const AskNightOwl = lazy(() => import("./AskNightOwl"));
const ExperimentLab = lazy(() => import("./ExperimentLab"));
const EvidenceCentre = lazy(() => import("./EvidenceCentre"));
const DemandInsights = lazy(() => import("./DemandInsights"));
const Simulator = lazy(() =>
  import("./Simulator").then((m) => ({ default: m.Simulator })),
);

installFavicon();
const client = new QueryClient({
  defaultOptions: {
    queries: { staleTime: Infinity, gcTime: 600000, retry: 1 },
  },
});
function defaults(m: Meta): Filters {
  return {
    city: "All cities",
    store_id: "All stores",
    hour_band: m.hours[0],
    experiment_group: m.groups[0],
    start_date: m.start,
    end_date: m.end,
  };
}
function FiltersPanel({
  m,
  f,
  set,
}: {
  m: Meta;
  f: Filters;
  set: (f: Filters) => void;
}) {
  const base = defaults(m);
  const opt = (key: keyof Filters, label: string, items: string[]) => (
    <label>
      {label}
      <Select
        label={label}
        value={f[key]}
        active={f[key] !== base[key]}
        options={items.map((x) => ({
          value: x,
          label:
            x === m.hours[0]
              ? "All hours"
              : x === "free_delivery"
                ? "Free delivery"
                : x === "control"
                  ? "Control"
                  : x.replace(" IST", ""),
        }))}
        onChange={(v) =>
          set({
            ...f,
            [key]: v,
            ...(key === "city" ? { store_id: base.store_id } : {}),
          })
        }
      />
    </label>
  );
  const ranges: { start: string; end: string; label: string }[] = [];
  for (let t = Date.parse(m.start); t <= Date.parse(m.end); t += 604800000) {
    const iso = (n: number) => new Date(n).toISOString().slice(0, 10);
    const start = iso(t),
      end = iso(Math.min(t + 518400000, Date.parse(m.end)));
    ranges.push({
      start,
      end,
      label: dateLabel(start) + " – " + dateLabel(end),
    });
  }
  const selected =
    ranges.find((w) => w.start === f.start_date && w.end === f.end_date)
      ?.start ??
    (f.start_date === m.start && f.end_date === m.end ? "" : "custom");
  const date = (k: "start_date" | "end_date", label: string) => (
    <label>
      {label}
      <input
        type="date"
        className={f[k] !== base[k] ? "active" : ""}
        value={f[k]}
        min={k === "start_date" ? m.start : f.start_date}
        max={k === "end_date" ? m.end : f.end_date}
        onChange={(e) => {
          if (e.target.validity.valid && e.target.value)
            set({ ...f, [k]: e.target.value });
        }}
      />
    </label>
  );
  return (
    <section className="filters">
      <div className="row">
        <h1>Executive Overview</h1>
        <button className="link" onClick={() => set(base)}>
          <RotateCcw size={15} />
          Reset filters
        </button>
      </div>
      <div className="fields">
        {opt("city", "City", [base.city, ...m.cities])}
        {opt("store_id", "Store", [
          base.store_id,
          ...(m.stores[f.city] ?? Object.values(m.stores).flat()),
        ])}
        <label>
          Week (IST)
          <Select
            label="Week (IST)"
            active={!!selected}
            value={selected || "all"}
            options={[
              { value: "all", label: "All weeks" },
              ...(selected === "custom"
                ? [{ value: "custom", label: "Custom dates", disabled: true }]
                : []),
              ...ranges.map((w) => ({ value: w.start, label: w.label })),
            ]}
            onChange={(v) => {
              const w = ranges.find((w) => w.start === v);
              set({
                ...f,
                start_date: w?.start ?? m.start,
                end_date: w?.end ?? m.end,
              });
            }}
          />
        </label>
        {date("start_date", "From (IST)")}
        {date("end_date", "Through (IST)")}
        {opt("hour_band", "Hour band (IST)", m.hours)}
        {opt("experiment_group", "Experiment group", m.groups)}
      </div>
    </section>
  );
}
function Signals({ d, go }: { d: Data; go: () => void }) {
  const s = d.signals;
  return (
    <section className="signals">
      <h2>
        <Activity size={20} />
        Operating Signals
      </h2>
      {s.current != null ? (
        <div className="stats">
          {[
            ["Current", s.current],
            ["Break-even", s.target],
            ["Additional needed", s.additional],
          ].map(([label, v]) => (
            <div key={label}>
              <small>{label}</small>
              <b>{dec(Number.isFinite(v) ? Number(v) : null)}</b>
            </div>
          ))}
        </div>
      ) : (
        <p>
          Volume targets require complete overnight shifts across all users.
        </p>
      )}
      <small>
        {s.current != null
          ? "Orders per store-night"
          : "Simulator uses the full post-launch city baseline."}
      </small>
      {s.strongest && (
        <p>
          By {d.fixed_cost_applied ? "" : "variable "}contribution per order,{" "}
          <b>{s.strongest}</b> leads and <b>{s.weakest}</b> ranks last.
        </p>
      )}
      <button className="primary" onClick={go}>
        Explore break-even <ArrowRight size={16} />
      </button>
    </section>
  );
}
function Dashboard({
  m,
  sim,
  standalone,
}: {
  m: Meta;
  sim: boolean;
  standalone: boolean;
}) {
  const [f, set] = useState(() => defaults(m));
  const [visit, resetVisit] = useState(0);
  const q = useQuery({
    enabled: !standalone,
    queryKey: ["overview", m.version, f],
    queryFn: ({ signal }) =>
      api<Data>("overview?" + new URLSearchParams(f), signal),
    placeholderData: keepPreviousData,
  });
  const city = m.cities.find((c) => m.stores[c].includes(f.store_id)) ?? f.city;
  return (
    <>
      <main hidden={sim || standalone} aria-busy={q.isPlaceholderData}>
        <div className="pair top">
          <FiltersPanel
            m={m}
            f={f}
            set={(next) => {
              set(next);
              resetVisit((x) => x + 1);
            }}
          />
          {q.data ? (
            <Signals
              d={q.data}
              go={() => {
                location.hash = "simulator";
              }}
            />
          ) : (
            <section>Loading operating signals…</section>
          )}
        </div>
        {q.isError ? (
          <p role="alert">
            {q.error.message} <button onClick={() => q.refetch()}>Retry</button>
          </p>
        ) : (
          q.data && <Report d={q.data} f={f} visit={visit} />
        )}
      </main>
      {sim && (
        <Suspense fallback={<main>Loading simulator…</main>}>
          <Simulator m={m} initial={city} />
        </Suspense>
      )}
    </>
  );
}
function App() {
  const [historyItems, setHistoryItems] = useState<Turn[]>([]);
  const [route, show] = useState(location.hash);
  const sim = route === "#simulator",
    lab = route === "#experiment",
    evidence = route === "#evidence",
    demand = route === "#demand",
    ask = route === "#ask",
    standalone = lab || evidence || demand || ask;
  const scroll = useRef(0);
  useEffect(() => {
    history.scrollRestoration = "manual";
    const change = () => {
      if (!sim && !standalone) scroll.current = scrollY;
      show(location.hash);
    };
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, [sim, standalone]);
  useLayoutEffect(() => {
    window.scrollTo(0, sim || standalone ? 0 : scroll.current);
  }, [sim, lab, standalone, demand, ask]);
  const meta = useQuery({
    enabled: !standalone,
    queryKey: ["filters"],
    queryFn: ({ signal }) => api<Meta>("filters", signal),
    staleTime: 30000,
    refetchInterval: 60000,
  });
  return (
    <>
      <header>
        <nav>
          <span className="brand">
            <Owl />
            <span>
              Night Owl<small>By Zipto</small>
            </span>
          </span>
          <a
            href="#overview"
            aria-current={!standalone && !sim ? "page" : undefined}
          >
            {sim ? <ArrowLeft size={17} /> : <LayoutDashboard size={16} />}
            {sim ? "Back to Overview" : "Overview"}
          </a>
          <a href="#experiment" aria-current={lab ? "page" : undefined}>
            <FlaskConical size={16} /> Experiment Lab
          </a>
          <a href="#evidence" aria-current={evidence ? "page" : undefined}>
            <Files size={16} /> Evidence Centre
          </a>
          <a href="#demand" aria-current={demand ? "page" : undefined}>
            <ChartNoAxesCombined size={16} /> Demand Insights
          </a>
          <a href="#ask" aria-current={ask ? "page" : undefined}>
            <MessagesSquare size={16} /> Ask Night Owl
          </a>
        </nav>
      </header>
      {meta.data ? (
        <Dashboard
          m={meta.data}
          key={meta.data.version}
          sim={sim}
          standalone={standalone}
        />
      ) : (
        !standalone && (
          <main role={meta.isError ? "alert" : "status"}>
            {meta.error?.message ?? "Loading Night Owl…"}
            {meta.isError && <button onClick={() => meta.refetch()}>Retry</button>}
          </main>
        )
      )}
      {ask && (
        <Suspense fallback={<main role="status">Loading Ask Night Owl…</main>}>
          <AskNightOwl turns={historyItems} setTurns={setHistoryItems} />
        </Suspense>
      )}
      {lab && (
        <Suspense fallback={<main role="status">Loading experiment…</main>}>
          <ExperimentLab />
        </Suspense>
      )}
      {demand && (
        <Suspense fallback={<main role="status">Loading demand insights…</main>}>
          <DemandInsights />
        </Suspense>
      )}
      {evidence && (
        <Suspense fallback={<main role="status">Loading evidence…</main>}>
          <EvidenceCentre />
        </Suspense>
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={client}>
    <App />
  </QueryClientProvider>,
);
