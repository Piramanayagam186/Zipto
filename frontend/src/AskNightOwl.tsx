import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowUp,
  ArrowUpRight,
  BookOpen,
  MessageCircleQuestion,
  Trash2,
} from "lucide-react";
import { Owl } from "./Controls";
import { api, type Models } from "./shared";
import "./ask.css";

export type Turn = { question: string; reply: Models["Reply"] };

function Answer({ reply }: { reply: Turn["reply"] }) {
  return (
    <article className="ask-answer">
      <h3>{reply.title}</h3>
      <p>{reply.answer}</p>
      {reply.detail && <p className="ask-note">{reply.detail}</p>}
      {reply.page && (
        <a
          href={
            reply.page === "memo"
              ? "/api/evidence/download/memo"
              : "#" + reply.page
          }
        >
          <BookOpen size={15} />
          {reply.source}
          <ArrowUpRight size={14} />
        </a>
      )}
    </article>
  );
}

export default function AskNightOwl({
  turns,
  setTurns,
}: {
  turns: Turn[];
  setTurns: (turns: Turn[]) => void;
}) {
  const options = useQuery({
    queryKey: ["ask-options"],
    queryFn: ({ signal }) => api<Models["Suggestions"]>("ask", signal),
  });
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");
  const active = useRef<AbortController | null>(null);
  const thread = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const panel = useRef<HTMLElement>(null);

  useEffect(() => () => active.current?.abort(), []);
  useLayoutEffect(() => {
    const el = thread.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [turns, pending, error]);

  async function submit(value: string) {
    const question = value.trim();
    if (!question || active.current) return;
    const controller = new AbortController();
    active.current = controller;
    setDraft("");
    setError("");
    setPending(question);
    if (panel.current && panel.current.getBoundingClientRect().top < 0)
      panel.current.scrollIntoView({ block: "start" });
    try {
      const request: Models["AskRequest"] = {
        question,
        previous_topic: turns.at(-1)?.reply.topic,
      };
      const reply = await api<Models["Reply"]>(
        "ask",
        controller.signal,
        request,
      );
      if (!controller.signal.aborted)
        setTurns([...turns.slice(-19), { question, reply }]);
    } catch (e) {
      if (!controller.signal.aborted) {
        setError(
          e instanceof Error
            ? e.message
            : "Unable to load this answer. Please retry.",
        );
        setDraft(question);
      }
    } finally {
      if (active.current === controller) {
        active.current = null;
        setPending("");
        if (window.innerWidth > 720)
          input.current?.focus({ preventScroll: true });
      }
    }
  }
  function clear() {
    active.current?.abort();
    active.current = null;
    setTurns([]);
    setPending("");
    setError("");
    setDraft("");
    input.current?.focus({ preventScroll: true });
  }
  const help = options.data;
  const prompt = (text: string, label = text) => (
    <button
      key={text}
      type="button"
      disabled={!!pending}
      onClick={() => submit(text)}
    >
      {label}
      <ArrowUpRight size={15} />
    </button>
  );
  return (
    <main className="ask">
      <div className="row">
        <div>
          <h1>Ask Night Owl</h1>
          <small>
            Rule-based analytics assistant · Verified Night Owl reports
          </small>
        </div>
        <button
          className="ask-clear"
          disabled={!turns.length && !pending && !draft && !error}
          onClick={clear}
        >
          <Trash2 size={15} /> Clear chat
        </button>
      </div>
      <div className="ask-layout">
        <section className="ask-chat" ref={panel} aria-label="Conversation">
          <div
            ref={thread}
            className="ask-thread"
            role="log"
            aria-label="Conversation history"
            tabIndex={0}
          >
            {!turns.length && !pending && (
              <div className="ask-welcome">
                <Owl />
                <h2>What would you like to know?</h2>
                <p>
                  Explore performance, compare stores or test a change in costs.
                  Each answer links to its evidence.
                </p>
                {help && (
                  <div className="ask-examples">
                    {[help.prompts[6], help.prompts[3], help.prompts[5]].map(
                      (text) => prompt(text),
                    )}
                  </div>
                )}
              </div>
            )}
            {turns.map((turn, i) => (
              <div className="ask-turn" key={i}>
                <p className="ask-question">{turn.question}</p>
                <Answer reply={turn.reply} />
              </div>
            ))}
            {pending && (
              <div className="ask-turn">
                <p className="ask-question">{pending}</p>
                <small role="status">Checking verified reports…</small>
              </div>
            )}
          </div>
          {error && <p role="alert">{error}</p>}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              submit(draft);
            }}
          >
            <input
              ref={input}
              aria-label="Business question"
              placeholder="Ask a question or enter Q1 to Q12"
              value={draft}
              readOnly={!!pending}
              maxLength={400}
              autoComplete="off"
              onChange={(e) => setDraft(e.target.value)}
            />
            <button
              className="primary"
              aria-label="Send question"
              disabled={!draft.trim() || !!pending}
            >
              <ArrowUp size={19} />
            </button>
          </form>
          <small>
            Last 20 turns in this tab · Avoid personal information.{" "}
            {turns.at(-1)?.reply.topic && "Try “What about Mumbai?”"}
          </small>
        </section>
        <section className="ask-guide">
          <h2>
            <MessageCircleQuestion size={19} />
            Suggested questions
          </h2>
          {options.isPending ? (
            <small>Loading suggestions…</small>
          ) : options.isError ? (
            <button onClick={() => options.refetch()}>Retry suggestions</button>
          ) : (
            help && (
              <>
                <div className="ask-prompts">
                  {help.prompts
                    .filter((_, i) => turns.length || ![6, 3, 5].includes(i))
                    .map((text) => prompt(text))}
                </div>
                <details>
                  <summary>12 official questions</summary>
                  {help.questions.map((q, i) =>
                    prompt("Q" + (i + 1), "Q" + (i + 1) + " · " + q),
                  )}
                </details>
                <details>
                  <summary>Night store IDs</summary>
                  <small>
                    Select a store for its post-launch night margin.
                  </small>
                  <div className="ask-stores">
                    {help.stores.map((id) =>
                      prompt("Night margin for " + id, id),
                    )}
                  </div>
                </details>
              </>
            )
          )}
        </section>
      </div>
    </main>
  );
}
