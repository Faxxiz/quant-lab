import { useCallback, useEffect, useState } from "react";
import {
  fetchPaperMarketDataStatus,
  fetchPaperSessions,
  fetchAgentCycles,
  type AgentCycle,
  type MarketDataOperations,
  type PaperSession,
} from "../api/research";
import { fetchCoverage, type CoverageResponse } from "../api/market-data";
import type { AppSection } from "../App";
import { Button } from "../components/ui/ActionButton";
import { Notice } from "../components/ui/Notice";

type Props = { onNavigate: (section: AppSection) => void };

const running = (status: AgentCycle["status"]) =>
  ["created", "queued", "running"].includes(status);

export function OverviewPage({ onNavigate }: Props) {
  const [cycles, setCycles] = useState<AgentCycle[]>([]);
  const [sessions, setSessions] = useState<PaperSession[]>([]);
  const [operations, setOperations] = useState<MarketDataOperations>({});
  const [coverage, setCoverage] = useState<CoverageResponse | null>(null);
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [nextCycles, nextSessions, nextOperations, nextCoverage] =
        await Promise.all([
          fetchAgentCycles(),
          fetchPaperSessions(),
          fetchPaperMarketDataStatus(),
          fetchCoverage(),
        ]);
      setCycles(nextCycles);
      setSessions(nextSessions);
      setOperations(nextOperations);
      setCoverage(nextCoverage);
      setError("");
      setLoaded(true);
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Workspace status unavailable.",
      );
      setLoaded(true);
    }
  }, []);

  useEffect(() => {
    const initial = window.setTimeout(() => void refresh(), 0);
    const timer = window.setInterval(() => void refresh(), 5000);
    return () => {
      window.clearTimeout(initial);
      window.clearInterval(timer);
    };
  }, [refresh]);

  const current = cycles.find((cycle) => running(cycle.status));
  const latest = current ?? cycles[0];
  const activeSessions = sessions.filter(
    (session) => session.status === "active",
  );
  const attention = sessions.filter((session) => {
    const state = operations[String(session.instrument_id)];
    return session.status === "error" || Boolean(state?.last_error);
  });
  const datasets =
    coverage?.datasets.filter((item) => item.interval === "1d") ?? [];

  if (!loaded) {
    return (
      <div className="loading-state" role="status">
        Loading workspace status…
      </div>
    );
  }

  return (
    <section className="market-data-page" aria-labelledby="overview-title">
      <header className="page-heading">
        <p className="eyebrow">LOCAL RESEARCH WORKSPACE</p>
        <h1 id="overview-title">Overview</h1>
        <p>
          Research progress, evidence, paper sessions, and data status in one
          place.
        </p>
      </header>
      {error && <Notice tone="error">{error}</Notice>}

      <section className="panel p-4" aria-label="Agent status">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="eyebrow">RESEARCH AGENT</p>
            <h2>
              {current
                ? `Cycle ${current.run_id} · ${current.status}`
                : latest
                  ? `Latest cycle · ${latest.status}`
                  : "No research cycle yet"}
            </h2>
            <p className="mt-1 text-sm text-muted-foreground">
              {latest?.results.phase ??
                "Add eligible US stock or ETF daily data, then start a bounded research cycle."}
            </p>
          </div>
          <Button onClick={() => onNavigate("Research")}>
            {current ? "View current cycle" : "Open research"}
          </Button>
        </div>
        {latest?.results.error && (
          <Notice tone="error">{latest.results.error}</Notice>
        )}
        {latest?.results.data_warnings?.length ? (
          <Notice tone="info">
            Data notes: {latest.results.data_warnings.join(" ")}
          </Notice>
        ) : null}
        {latest?.results.candidates?.length ? (
          <div className="mt-4 grid gap-2 sm:grid-cols-3">
            <p>{latest.results.candidates.length} candidates evaluated</p>
            <p>
              Selected: {String(latest.results.selected_candidate ?? "None")}
            </p>
            <p>
              {
                latest.results.candidates.filter(
                  (candidate) => candidate.lifecycle === "validated",
                ).length
              }{" "}
              passed validation
            </p>
            <ul className="sm:col-span-3 grid gap-1 text-sm text-muted-foreground">
              {latest.results.candidates
                .filter((candidate) => candidate.lifecycle === "rejected")
                .slice(0, 3)
                .map((candidate) => (
                  <li key={String(candidate.candidate_id)}>
                    Rejected {String(candidate.candidate_id)}:{" "}
                    {Array.isArray(candidate.rejection_reasons)
                      ? candidate.rejection_reasons.join("; ")
                      : "insufficient evidence"}
                  </li>
                ))}
            </ul>
          </div>
        ) : null}
      </section>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <section className="panel p-4" aria-label="Paper trading health">
          <p className="eyebrow">PAPER TRADING · SIMULATED</p>
          <h2>
            {activeSessions.length} active session
            {activeSessions.length === 1 ? "" : "s"}
          </h2>
          {sessions.length === 0 ? (
            <p className="mt-2 text-sm text-muted-foreground">
              No sessions yet. A validated candidate with sufficient holdout
              evidence is required.
            </p>
          ) : (
            <ul className="mt-2 grid gap-2 text-sm">
              {sessions.slice(0, 4).map((session) => {
                const state = operations[String(session.instrument_id)];
                return (
                  <li
                    key={session.session_id}
                    className="rounded border border-border/70 p-3"
                  >
                    <strong>
                      {session.status} · instrument {session.instrument_id}
                    </strong>
                    <p className="text-muted-foreground">
                      Last candle{" "}
                      {state?.latest_candle_date ??
                        session.last_date ??
                        "unknown"}{" "}
                      ·{" "}
                      {state?.last_error
                        ? `Needs attention: ${state.last_error}`
                        : (state?.status ?? "Waiting for market data status")}
                    </p>
                  </li>
                );
              })}
            </ul>
          )}
          {attention.length > 0 && (
            <p className="mt-2 text-sm text-destructive">
              {attention.length} session{attention.length === 1 ? "" : "s"} need
              attention.
            </p>
          )}
          <Button
            className="mt-3"
            variant="secondary"
            onClick={() => onNavigate("Paper Trading")}
          >
            Manage paper sessions
          </Button>
        </section>

        <section className="panel p-4" aria-label="Market data status">
          <p className="eyebrow">LOCAL MARKET DATA</p>
          <h2>
            {coverage?.candle_count ?? 0} daily candles · {datasets.length}{" "}
            datasets
          </h2>
          {datasets.length ? (
            <ul className="mt-2 grid gap-2 text-sm">
              {datasets.slice(0, 4).map((dataset) => (
                <li
                  key={`${dataset.instrument_id}-${dataset.price_basis}`}
                  className="flex justify-between gap-3 rounded border border-border/70 p-3"
                >
                  <span>
                    {dataset.symbol} · {dataset.price_basis}
                  </span>
                  <span className="text-muted-foreground">
                    through {dataset.last_date}
                    {dataset.issues.length
                      ? ` · ${dataset.issues.length} quality flags`
                      : ""}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-sm text-muted-foreground">
              No daily data stored. Import history from an eligible US stock or
              ETF.
            </p>
          )}
          <Button
            className="mt-3"
            variant="secondary"
            onClick={() => onNavigate("Market Data")}
          >
            Review market data
          </Button>
        </section>
      </div>
      <p className="mt-4 text-xs text-muted-foreground">
        Stored candle dates describe local coverage; they do not prove provider
        completeness or real-time freshness. No profitability is assumed.
      </p>
    </section>
  );
}
