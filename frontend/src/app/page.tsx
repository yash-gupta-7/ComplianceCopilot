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

type QueryResponse = {
  answer: string | null;
  citations: Citation[];
  confidence: number;
  refused: boolean;
  refusal_reason: string | null;
};

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const EXAMPLE_QUESTIONS = [
  "Is multi-factor authentication mandatory for remote access?",
  "How quickly must a suspected data breach be reported to the DPO?",
  "What is the retention period for financial transaction records?",
  "What does NFS-POL-008 say about destroying decommissioned media?",
  "What is the company's policy on office parking allocation?",
];

function ConfidenceBadge({ confidence }: { confidence: number }) {
  const pct = Math.round(confidence * 100);
  const tone =
    confidence >= 0.8
      ? "bg-green-100 text-green-800 dark:bg-green-900/40 dark:text-green-300"
      : confidence >= 0.5
      ? "bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300"
      : "bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-300";
  return (
    <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${tone}`}>
      {pct}% confidence
    </span>
  );
}

function StatusBadge({ status }: { status: string }) {
  if (status === "superseded") {
    return (
      <span className="rounded-full bg-red-100 px-2 py-0.5 text-[11px] font-medium text-red-800 dark:bg-red-900/40 dark:text-red-300">
        superseded
      </span>
    );
  }
  return null;
}

function CitationCard({ citation }: { citation: Citation }) {
  return (
    <li className="rounded-lg border border-zinc-200 bg-white p-3 text-sm dark:border-zinc-800 dark:bg-zinc-950">
      <div className="mb-1 flex flex-wrap items-center gap-2">
        <span className="font-mono text-xs font-semibold text-zinc-700 dark:text-zinc-300">
          {citation.doc_code}
          {citation.clause_no ? ` · ${citation.clause_no}` : ""}
        </span>
        <StatusBadge status={citation.status} />
      </div>
      <p className="text-zinc-800 dark:text-zinc-200">{citation.title}</p>
      <p className="text-xs text-zinc-500 dark:text-zinc-500">{citation.entity}</p>
      <p className="mt-2 border-l-2 border-zinc-200 pl-2 text-zinc-600 italic dark:border-zinc-700 dark:text-zinc-400">
        &ldquo;{citation.snippet}&rdquo;
      </p>
    </li>
  );
}

export default function Home() {
  const [question, setQuestion] = useState("");
  const [state, setState] = useState<"idle" | "loading" | "done" | "error">("idle");
  const [result, setResult] = useState<QueryResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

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

  return (
    <div className="mx-auto flex min-h-screen w-full max-w-2xl flex-col gap-6 bg-zinc-50 px-6 py-12 font-sans dark:bg-black">
      <header className="text-center">
        <h1 className="text-2xl font-semibold text-zinc-900 dark:text-zinc-50">
          Compliance Copilot
        </h1>
        <p className="mt-1 text-sm text-zinc-500 dark:text-zinc-400">
          Ask a question about Northwind&rsquo;s policy corpus. Answers are grounded in the
          retrieved documents, with citations &mdash; or a refusal when the corpus doesn&rsquo;t
          say.
        </p>
      </header>

      <form onSubmit={handleSubmit} className="flex flex-col gap-2">
        <textarea
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="e.g. Is multi-factor authentication mandatory for remote access?"
          rows={3}
          className="w-full resize-none rounded-lg border border-zinc-300 bg-white p-3 text-sm text-zinc-900 shadow-sm focus:border-zinc-500 focus:outline-none dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100"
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
          className="self-end rounded-lg bg-zinc-900 px-4 py-2 text-sm font-medium text-white transition disabled:cursor-not-allowed disabled:opacity-40 dark:bg-zinc-100 dark:text-zinc-900"
        >
          {state === "loading" ? "Thinking…" : "Ask"}
        </button>
      </form>

      <div className="flex flex-wrap gap-2">
        {EXAMPLE_QUESTIONS.map((q) => (
          <button
            key={q}
            type="button"
            onClick={() => {
              setQuestion(q);
              ask(q);
            }}
            className="rounded-full border border-zinc-300 px-3 py-1 text-xs text-zinc-600 hover:bg-zinc-100 dark:border-zinc-700 dark:text-zinc-400 dark:hover:bg-zinc-900"
          >
            {q}
          </button>
        ))}
      </div>

      {state === "error" && errorMessage && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300">
          {errorMessage}
        </div>
      )}

      {state === "done" && result && result.refused && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 dark:border-amber-900/50 dark:bg-amber-950/30">
          <p className="text-sm font-medium text-amber-900 dark:text-amber-300">
            I can&rsquo;t answer this from the policy corpus.
          </p>
          {result.refusal_reason && (
            <p className="mt-1 text-sm text-amber-800 dark:text-amber-400">
              {result.refusal_reason}
            </p>
          )}
        </div>
      )}

      {state === "done" && result && !result.refused && (
        <div className="flex flex-col gap-4">
          <div className="rounded-lg border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-950">
            <div className="mb-2 flex items-center justify-between gap-2">
              <span className="text-xs font-medium tracking-wide text-zinc-500 uppercase">
                Answer
              </span>
              <ConfidenceBadge confidence={result.confidence} />
            </div>
            <p className="text-zinc-900 dark:text-zinc-100">{result.answer}</p>
          </div>

          {result.citations.length > 0 && (
            <div>
              <p className="mb-2 text-xs font-medium tracking-wide text-zinc-500 uppercase">
                Sources
              </p>
              <ul className="flex flex-col gap-2">
                {result.citations.map((c, i) => (
                  <CitationCard key={`${c.document_id}-${c.clause_no}-${i}`} citation={c} />
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
