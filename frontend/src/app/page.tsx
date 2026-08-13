"use client";

import { useEffect, useState } from "react";

/**
 * Scaffold placeholder (task 1). The real single-shot Q&A screen gets built
 * in task 7, once the backend has a /query endpoint to call. For now this
 * just proves the frontend -> backend -> db wiring works end to end.
 */
export default function Home() {
  const [status, setStatus] = useState<"loading" | "ok" | "error">("loading");
  const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

  useEffect(() => {
    fetch(`${apiUrl}/health`)
      .then((res) => (res.ok ? res.json() : Promise.reject(res.status)))
      .then(() => setStatus("ok"))
      .catch(() => setStatus("error"));
  }, [apiUrl]);

  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-zinc-50 font-sans dark:bg-black">
      <h1 className="text-2xl font-semibold text-zinc-900 dark:text-zinc-50">
        Compliance Copilot
      </h1>
      <p className="text-zinc-600 dark:text-zinc-400">
        Scaffold checkpoint &mdash; backend connection:{" "}
        <span
          className={
            status === "ok"
              ? "font-medium text-green-600"
              : status === "error"
              ? "font-medium text-red-600"
              : "font-medium text-zinc-500"
          }
        >
          {status === "loading" ? "checking..." : status === "ok" ? "connected" : "unreachable"}
        </span>
      </p>
      <p className="max-w-md text-center text-sm text-zinc-500">
        The query screen lands here once retrieval + generation are wired up.
      </p>
    </div>
  );
}
