import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Check, Copy, Download, ShieldCheck, ChevronDown } from "lucide-react";
import { api, Table, type Models } from "./shared";
import "./evidence.css";

type Data = Models["Evidence"];
const downloads = [
  ["report", "Submission report · PDF"],
  ["memo", "CFO memo · PDF"],
  ["judgment", "AI judgment · MD"],
  ["quality", "Quality audit · JSON"],
  ["answers", "Answers and SQL · CSV"],
];

function Grid({ title, data }: { title: string; data: Models["Grid"] }) {
  return <Table title={title} heads={data.headers} rows={data.rows} />;
}

function Quality({ data: d }: { data: Data }) {
  const q = d.quality,
    rows = q.reconciliation.rows;
  return (
    <>
      <div className="pair top">
        <section>
          <h2>Row reconciliation</h2>
          <Grid title="Row reconciliation" data={q.reconciliation} />
          <small>
            The last step filters cancelled orders from delivery metrics. They
            remain in the cleaned order table.
          </small>
        </section>
        <section className="signals">
          <h2>
            <ShieldCheck size={20} /> Raw file integrity
          </h2>
          <div className="stats">
            <div>
              <small>Raw rows</small>
              <b>{rows[0][2]}</b>
            </div>
            <div>
              <small>Final deliveries</small>
              <b>{rows.at(-1)![2]}</b>
            </div>
          </div>
          <p>
            All {Object.keys(q.checksums).length} original files matched their
            SHA-256 checksums at export. The audit download includes the digests
            and reproduction commands.
          </p>
          <a href="/api/evidence/download/quality" download>
            <Download size={16} /> Download audit
          </a>
        </section>
      </div>
      <section className="quality">
        <h2>Cleaning and validation</h2>
        <small>
          Counts overlap. Only the changes in the reconciliation reduce the
          delivery count. City and timestamp corrections retain rows.
        </small>
        <Grid title="Quality checks" data={q.issues} />
      </section>
    </>
  );
}

function SQL({ sql }: { sql: string }) {
  const [state, set] = useState("Copy SQL");
  const tokens = sql.split(
    /(--[^\n]*|'(?:''|[^'])*'|\b(?:SELECT|COUNT|FROM|JOIN|ON|WITH|SUM|AS|ORDER|BY|DESC|ASC|GROUP|OVER|WHERE|AVG|MAX|MIN|CAST|ROUND|COALESCE|NULLIF|CASE|LEFT|THEN|ELSE|END|WHEN|AND|NOT|DISTINCT|CROSS|INNER|RANK|DOUBLE|TRUE|FALSE)\b|\b\d+(?:\.\d+)?\b)/gi,
  );
  async function copy() {
    try {
      await navigator.clipboard.writeText(sql);
      set("Copied");
    } catch {
      set("Select SQL and copy manually");
    }
    window.setTimeout(() => set("Copy SQL"), 3000);
  }
  return (
    <>
      <div className="row">
        <h3>DuckDB SQL</h3>
        <button onClick={copy} aria-live="polite">
          {state === "Copied" ? <Check size={15} /> : <Copy size={15} />}
          {state}
        </button>
      </div>
      <pre tabIndex={0}>
        <code>
          {tokens.map((t, i) =>
            i % 2 === 0 ? (
              t
            ) : (
              <span
                key={i}
                className={
                  t.startsWith("--")
                    ? "comment"
                    : /^['0-9]/.test(t)
                      ? "literal"
                      : "keyword"
                }
              >
                {t}
              </span>
            ),
          )}
        </code>
      </pre>
    </>
  );
}

function Questions({ data: d }: { data: Data }) {
  return (
    <>
      <section className="questions">
        <h2>Official answers</h2>
        <small>
          All 16 weeks span 3 Aug – 22 Nov 2026. Launch was 28 Sep. Night covers
          00:00–03:59 IST. Run queries from the project root using
          data/processed/night_owl.duckdb. Q11 reads the original CSV.
        </small>
        {d.questions.map((q) => (
          <details key={q.number}>
            <summary>
              <b>Q{q.number}</b>
              <div>
                {q.question}
                <p>{q.answer}</p>
              </div>
              <small>{q.scope}</small>
              <ChevronDown size={17} />
            </summary>
            <div className="question-body">
              <Grid title={"Q" + q.number + " result"} data={q.result} />
              <small>{q.definition}</small>
              <SQL sql={q.sql} />
              <small>{q.source}</small>
            </div>
          </details>
        ))}
      </section>
      <section>
        <h2>Contribution by city and hour</h2>
        <small>Post-launch · INR per delivered order · Full night shifts</small>
        <Grid title="City shift economics" data={d.shifts} />
        <p>{d.economics_note}</p>
        <details>
          <summary>Hourly variable contribution · 24 IST bands</summary>
          <Grid title="Hourly variable CM" data={d.hourly} />
        </details>
      </section>
    </>
  );
}

const tabs = ["Data Quality", "Business Questions"];
export default function EvidenceCentre() {
  const [tab, set] = useState(0);
  const q = useQuery({
    queryKey: ["evidence"],
    queryFn: ({ signal }) => api<Data>("evidence", signal),
    staleTime: 60000,
  });
  return (
    <main className="evidence">
      <div className="row">
        <h1>Evidence Centre</h1>
        <div className="switch" role="tablist" aria-label="Evidence">
          {tabs.map((name, i) => (
            <button
              role="tab"
              id={"tab" + i}
              key={name}
              aria-controls="evidence-panel"
              aria-selected={i === tab}
              aria-pressed={i === tab}
              tabIndex={i === tab ? 0 : -1}
              onKeyDown={(e) => {
                if (["ArrowLeft", "ArrowRight"].includes(e.key)) {
                  e.preventDefault();
                  set(1 - i);
                  document.getElementById("tab" + (1 - i))?.focus();
                }
              }}
              onClick={() => set(i)}
            >
              {name}
            </button>
          ))}
        </div>
      </div>
      <div className="downloads">
        {downloads.map(([key, title]) => (
          <a key={key} download href={"/api/evidence/download/" + key}>
            <Download size={15} />
            {title}
          </a>
        ))}
      </div>
      <div id="evidence-panel" role="tabpanel" aria-labelledby={"tab" + tab}>
        {q.isPending ? (
          <p role="status">Loading evidence…</p>
        ) : q.isError ? (
          <section role="alert">
            {q.error.message}
            <button onClick={() => q.refetch()}>Retry</button>
          </section>
        ) : tab === 0 ? (
          <Quality data={q.data} />
        ) : (
          <Questions data={q.data} />
        )}
      </div>
    </main>
  );
}
