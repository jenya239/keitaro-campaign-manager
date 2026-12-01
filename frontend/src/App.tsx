import { useEffect, useState } from "react";

type Health = {
  status: string;
  mode: string;
  keitaro: string;
};

export function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/health", { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) {
          throw new Error(`Health check returned ${response.status}`);
        }
        return (await response.json()) as Health;
      })
      .then(setHealth)
      .catch((reason: unknown) => {
        if (reason instanceof DOMException && reason.name === "AbortError") {
          return;
        }
        setError(reason instanceof Error ? reason.message : "API is unavailable");
      });
    return () => controller.abort();
  }, []);

  return (
    <main className="shell">
      <header className="topbar">
        <p className="wordmark">Campaign ledger</p>
        <p className="mode">{health ? health.keitaro : "…"}</p>
      </header>
      <section className="panel">
        <h1>Keitaro campaign manager</h1>
        {error ? <p role="alert">{error}</p> : null}
        {!error && !health ? <p>Loading…</p> : null}
        {health ? (
          <p>
            API is {health.status}. Tracker mode is {health.mode}.
          </p>
        ) : null}
      </section>
    </main>
  );
}
