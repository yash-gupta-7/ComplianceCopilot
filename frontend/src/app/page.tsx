"use client";

import { FormEvent, useState } from "react";

type Citation = {
  document_id: number;
  doc_code: string;
  title: string;
  entity: string;
  status: string;
  clause_no: string | null;
  snippet: string;
};

type ReviewStatus = "approved" | "rejected" | null;

type QueryResponse = {
  id: number | null;
  answer: string | null;
  citations: Citation[];
  confidence: number;
  refused: boolean;
  refusal_reason: string | null;
  review_status: ReviewStatus;
};

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const EXAMPLE_QUESTIONS = [
  "Is multi-factor authentication mandatory for remote access?",
  "How quickly must a suspected data breach be reported to the DPO?",
  "What is the retention period for financial transaction records?",
  "What does NFS-POL-008 say about destroying decommissioned media?",
  "If a breach at Northwind Financial Services was discovered on 2026-03-01 at 09:00, what is the exact deadline to report it to the DPO?",
  "What is the company's policy on office parking allocation?",
];

function Seal({ confidence, refused }: { confidence: number; refused: boolean }) {
  const pct = Math.round(confidence * 100);
  let label: string;
  let tone: string;
  let border: string;
  let rule: string;

  if (refused) {
    label = "Not on file";
    tone = "text-brick";
    border = "border-brick";
    rule = "bg-brick";
  } else if (confidence >= 0.8) {
    label = "Verified";
    tone = "text-navy";
    border = "border-navy";
    rule = "bg-navy";
  } else if (confidence >= 0.5) {
    label = "Partial match";
    tone = "text-brass";
    border = "border-brass";
    rule = "bg-brass";
  } else {
    label = "Low confidence";
    tone = "text-brick";
    border = "border-brick";
    rule = "bg-brick";
  }

  return (
    <div className={`seal shrink-0 rounded-full border ${border} p-1`} aria-hidden="true">
      <div
        className={`flex h-[76px] w-[76px] flex-col items-center justify-center gap-1 rounded-full border ${border}`}
      >
        <span className={`font-mono text-[8.5px] font-semibold tracking-[0.12em] uppercase ${tone}`}>
          {label}
        </span>
        {!refused && (
          <>
            <span className={`h-px w-5 ${rule} opacity-50`} />
            <span className={`font-mono text-[15px] font-semibold ${tone}`}>{pct}%</span>
          </>
        )}
      </div>
    </div>
  );
}

function CitationTab({ citation }: { citation: Citation }) {
  const superseded = citation.status === "superseded";
  return (
    <li className="mt-3 border border-rule bg-paper-raised p-4 first:mt-0">
      <div className="mb-2 flex items-center gap-2 border-b border-rule pb-2">
        <span className="font-mono text-[11px] font-medium tracking-wide text-navy">
          {citation.doc_code}
          {citation.clause_no ? ` · ${citation.clause_no}` : ""}
        </span>
        {superseded && (
          <span className="font-mono text-[10px] font-medium tracking-[0.1em] text-brick uppercase">
            Superseded
          </span>
        )}
      </div>
      <p className="font-display text-[15px] text-ink">{citation.title}</p>
      <p className="mt-0.5 font-mono text-[11px] text-ink-soft">{citation.entity}</p>
      <p className="mt-2 border-l-2 border-rule pl-3 font-display text-[14px] text-ink-soft italic">
        &ldquo;{citation.snippet}&rdquo;
      </p>
    </li>
  );
}

function ReviewControls({
  status,
  pending,
  onReview,
}: {
  status: ReviewStatus;
  pending: boolean;
  onReview: (status: "approved" | "rejected") => void;
}) {
  if (status) {
    const tone = status === "approved" ? "text-navy" : "text-brick";
    return (
      <p className={`font-mono text-[11px] font-medium tracking-[0.12em] uppercase ${tone}`}>
        Reviewed &middot; {status}
      </p>
    );
  }
  return (
    <div className="flex items-center gap-3">
      <span className="font-mono text-[11px] font-medium tracking-[0.12em] text-ink-soft uppercase">
        Mark this finding
      </span>
      <button
        type="button"
        disabled={pending}
        onClick={() => onReview("approved")}
        className="border border-navy px-2.5 py-1 font-mono text-[11px] font-medium tracking-[0.1em] text-navy uppercase transition hover:bg-navy-soft disabled:opacity-40"
      >
        Approve
      </button>
      <button
        type="button"
        disabled={pending}
        onClick={() => onReview("rejected")}
        className="border border-brick px-2.5 py-1 font-mono text-[11px] font-medium tracking-[0.1em] text-brick uppercase transition hover:bg-brick-soft disabled:opacity-40"
      >
        Reject
      </button>
    </div>
  );
}

export default function Home() {
  const [question, setQuestion] = useState("");
  const [state, setState] = useState<"idle" | "loading" | "done" | "error">("idle");
  const [result, setResult] = useState<QueryResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [reviewPending, setReviewPending] = useState(false);

  async function ask(q: string) {
    const trimmed = q.trim();
    if (!trimmed || state === "loading") return;
    setState("loading");
    setResult(null);
    setErrorMessage(null);
    try {
      const res = await fetch(`${API_URL}/query`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: trimmed }),
      });
      if (res.status === 503) {
        // Generation service unreachable -- distinct from "the corpus doesn't
        // say" (that's a normal refused response with a 200, handled below).
        throw new Error(
          "The answer-generation service is temporarily unavailable. Please try again in a moment."
        );
      }
      if (!res.ok) {
        throw new Error(`Server responded with ${res.status}`);
      }
      const data: QueryResponse = await res.json();
      setResult(data);
      setState("done");
    } catch (err) {
      setErrorMessage(
        err instanceof Error && err.message.startsWith("The answer-generation service")
          ? err.message
          : "Couldn't reach the Compliance Copilot backend. Make sure the API is running and reachable at " +
              API_URL +
              "."
      );
      setState("error");
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    ask(question);
  }

  async function submitReview(newStatus: "approved" | "rejected") {
    if (!result?.id || reviewPending) return;
    setReviewPending(true);
    try {
      const res = await fetch(`${API_URL}/history/${result.id}/review`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: newStatus }),
      });
      if (!res.ok) throw new Error(`Server responded with ${res.status}`);
      setResult({ ...result, review_status: newStatus });
    } catch {
      // Non-critical: leave the buttons active so the reviewer can retry.
    } finally {
      setReviewPending(false);
    }
  }

  return (
    <div className="mx-auto flex min-h-screen w-full max-w-2xl flex-col px-6 py-14 font-body">
      <header className="border-b border-rule pb-6">
        <p className="font-mono text-[11px] font-medium tracking-[0.2em] text-ink-soft uppercase">
          Northwind Financial Services &middot; Policy Registry
        </p>
        <h1 className="mt-2 font-display text-4xl font-medium text-ink">
          Compliance Copilot
        </h1>
        <p className="mt-3 max-w-lg font-display text-[15px] text-ink-soft italic">
          Ask a question about the policy corpus. Every answer is grounded in the retrieved
          clauses and cited &mdash; or refused, cleanly, when the register has no entry for it.
        </p>
      </header>

      <form onSubmit={handleSubmit} className="mt-8 flex flex-col gap-3">
        <label
          htmlFor="question"
          className="font-mono text-[11px] font-medium tracking-[0.15em] text-ink-soft uppercase"
        >
          Inquiry
        </label>
        <textarea
          id="question"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="e.g. Is multi-factor authentication mandatory for remote access?"
          rows={3}
          className="w-full resize-none border border-rule bg-paper-raised p-3 font-body text-[15px] text-ink placeholder:text-ink-soft/60 focus:border-navy focus:ring-1 focus:ring-navy focus:outline-none"
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              ask(question);
            }
          }}
        />
        <button
          type="submit"
          disabled={state === "loading" || !question.trim()}
          className="self-start bg-navy px-5 py-2 font-mono text-[12px] font-medium tracking-[0.1em] text-paper uppercase transition disabled:cursor-not-allowed disabled:opacity-40"
        >
          {state === "loading" ? "Consulting the register…" : "Submit inquiry"}
        </button>
      </form>

      <div className="mt-6">
        <p className="font-mono text-[11px] font-medium tracking-[0.15em] text-ink-soft uppercase">
          Sample inquiries
        </p>
        <div className="mt-2 flex flex-wrap gap-2">
          {EXAMPLE_QUESTIONS.map((q) => (
            <button
              key={q}
              type="button"
              onClick={() => {
                setQuestion(q);
                ask(q);
              }}
              className="border-l-2 border-brass bg-paper-raised px-3 py-1.5 text-left font-body text-[12.5px] text-ink-soft transition hover:border-navy hover:text-ink"
            >
              {q}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-10">
        {state === "loading" && (
          <div className="border-t-2 border-brass pt-3">
            <div className="h-px w-full bg-rule">
              <div className="pulse-rule h-px w-1/3 bg-brass" />
            </div>
            <p className="mt-3 font-mono text-[11px] tracking-[0.1em] text-ink-soft uppercase">
              Cross-referencing the corpus…
            </p>
          </div>
        )}

        {state === "error" && errorMessage && (
          <div className="border-l-2 border-brick bg-brick-soft px-4 py-3">
            <p className="font-mono text-[11px] font-medium tracking-[0.1em] text-brick uppercase">
              Unable to reach the registry
            </p>
            <p className="mt-1 font-body text-[14px] text-ink">{errorMessage}</p>
          </div>
        )}

        {state === "done" && result && result.refused && (
          <div className="flex items-start gap-4 border border-rule bg-paper-raised p-5">
            <Seal confidence={0} refused />
            <div>
              <p className="font-display text-[16px] text-ink">
                Not found in the policy corpus.
              </p>
              {result.refusal_reason && (
                <p className="mt-1 font-body text-[13.5px] text-ink-soft">
                  {result.refusal_reason}
                </p>
              )}
            </div>
          </div>
        )}

        {state === "done" && result && !result.refused && (
          <div className="flex flex-col gap-6">
            <div className="border border-rule bg-paper-raised p-5">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <p className="font-mono text-[11px] font-medium tracking-[0.15em] text-ink-soft uppercase">
                    Finding
                  </p>
                  <p className="mt-2 font-display text-[17px] text-ink">{result.answer}</p>
                </div>
                <Seal confidence={result.confidence} refused={false} />
              </div>
            </div>

            {result.citations.length > 0 && (
              <div>
                <p className="font-mono text-[11px] font-medium tracking-[0.15em] text-ink-soft uppercase">
                  Cited clauses
                </p>
                <ul>
                  {result.citations.map((c, i) => (
                    <CitationTab key={`${c.document_id}-${c.clause_no}-${i}`} citation={c} />
                  ))}
                </ul>
              </div>
            )}

            {result.id !== null && (
              <ReviewControls
                status={result.review_status}
                pending={reviewPending}
                onReview={submitReview}
              />
            )}
          </div>
        )}
      </div>
    </div>
  );
}
