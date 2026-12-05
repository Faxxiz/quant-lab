import { useCallback, useEffect, useState } from "react";
import {
  cancelAgentCycle,
  fetchAgentCycles,
  startAgentCycle,
  type AgentCycle,
} from "../api/research";
import { Button } from "../components/ui/ActionButton";
import { Notice } from "../components/ui/Notice";

const active = (status: AgentCycle["status"]) =>
  status === "created" || status === "queued" || status === "running";

function pct(value: unknown) {
  return typeof value === "number" ? `${(value * 100).toFixed(2)}%` : "—";
}

export function ResearchAgentPage() {
  const [cycles, setCycles] = useState<AgentCycle[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const refresh = useCallback(async () => {
    try {
      setCycles(await fetchAgentCycles());
      setError("");
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Could not load research history.",
      );
    }
  }, []);
  useEffect(() => {
    const initial = window.setTimeout(() => void refresh(), 0);
    const timer = window.setInterval(() => void refresh(), 2000);
    return () => {
      window.clearTimeout(initial);
      window.clearInterval(timer);
    };
  }, [refresh]);

  const current = cycles.find((cycle) => active(cycle.status));
  async function start() {
    setBusy(true);
    setError("");
    try {
      await startAgentCycle();
      await refresh();
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "Could not start research.",
      );
    } finally {
      setBusy(false);
    }
  }
  async function cancel() {
    if (!current) return;
    try {
      await cancelAgentCycle(current.run_id);
      await refresh();
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "Could not cancel research.",
      );
    }
  }

  return (
    <section
      className="market-data-page"
      aria-labelledby="research-agent-title"
    >
      <header className="page-heading">
        <p className="eyebrow">AUTONOMOUS LOCAL RESEARCH</p>
        <h1 id="research-agent-title">Research agent</h1>
        <p>
          Quant Lab explores a bounded set of long-only daily strategies from
          your saved market data.
        </p>
      </header>
      {error && <Notice tone="error">{error}</Notice>}
      <section className="panel p-4" aria-label="Current research cycle">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2>
              {current
                ? `Cycle ${current.run_id}: ${current.status}`
                : "Agent idle"}
            </h2>
            <p>
              {current?.results.phase ??
                "Start a cycle to generate and evaluate candidates."}
            </p>
          </div>
          {current ? (
            <Button variant="secondary" onClick={() => void cancel()}>
              Cancel cycle
            </Button>
          ) : (
            <Button onClick={() => void start()} disabled={busy}>
              {busy ? "Starting…" : "Start research cycle"}
            </Button>
          )}
        </div>
        {current && (
          <div className="mt-4 grid gap-2 text-sm sm:grid-cols-3">
            <span>
              Generated: {current.results.candidates?.length ?? 0} / 12
            </span>
            <span>
              Seed:{" "}
              {String(
                current.configuration.seed ?? current.results.seed ?? "—",
              )}
            </span>
            <span>
              Selected:{" "}
              {String(current.results.selected_candidate ?? "None yet")}
            </span>
          </div>
        )}
      </section>
      {current?.results.data_warnings &&
        current.results.data_warnings.length > 0 && (
          <Notice tone="info">
            Dataset warnings: {current.results.data_warnings.join(" ")}
          </Notice>
        )}
      {current?.results.candidates && current.results.candidates.length > 0 && (
        <section
          className="panel p-4"
          aria-labelledby="candidate-results-title"
        >
          <h2 id="candidate-results-title">Candidate experiments</h2>
          <div className="mt-3 grid gap-3">
            {current.results.candidates.map((candidate) => {
              const selection = candidate.selection as
                Record<string, unknown> | undefined;
              const training = candidate.training as
                Record<string, unknown> | undefined;
              const stress = candidate.fee_slippage_stress as
                Record<string, unknown> | undefined;
              const rank = Array.isArray(current.results.ranked_candidates)
                ? current.results.ranked_candidates.indexOf(
                    candidate.candidate_id,
                  )
                : -1;
              return (
                <article
                  className="rounded-lg border border-border/70 p-4"
                  key={String(candidate.candidate_id)}
                >
                  <div className="flex flex-wrap justify-between gap-2">
                    <h3>
                      {rank >= 0 ? `Rank ${rank + 1} · ` : ""}
                      {String(candidate.hypothesis)}
                    </h3>
                    <span className="badge badge-muted">
                      {String(candidate.lifecycle)}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-muted-foreground">
                    Experiment {String(candidate.experiment_run_id)} ·{" "}
                    {String(candidate.candidate_id)}
                  </p>
                  <div className="mt-3 grid gap-2 text-sm sm:grid-cols-4">
                    <span>
                      Selection return: {pct(selection?.percentage_return)}
                    </span>
                    <span>Drawdown: {pct(selection?.maximum_drawdown)}</span>
                    <span>
                      Trades: {String(selection?.completed_trade_count ?? "—")}
                    </span>
                    <span>10 bps stress: {pct(stress?.percentage_return)}</span>
                  </div>
                  <p className="mt-2 text-xs text-muted-foreground">
                    Training to selection change:{" "}
                    {pct(candidate.training_to_selection_degradation)} · Score{" "}
                    {typeof candidate.score === "number"
                      ? candidate.score.toFixed(4)
                      : "—"}
                  </p>
                  {Array.isArray(candidate.rejection_reasons) &&
                    candidate.rejection_reasons.length > 0 && (
                      <p className="mt-2 text-sm text-muted-foreground">
                        Rejected: {candidate.rejection_reasons.join("; ")}
                      </p>
                    )}
                  {typeof candidate.holdout === "object" &&
                    candidate.holdout !== null && (
                      <div className="mt-2 text-sm">
                        <p>
                          Final holdout, evaluated after selection freeze:{" "}
                          {pct(
                            (candidate.holdout as Record<string, unknown>)
                              .percentage_return,
                          )}{" "}
                          ·{" "}
                          {String(
                            (candidate.holdout as Record<string, unknown>)
                              .completed_trade_count,
                          )}{" "}
                          trades
                        </p>
                        <p className="text-xs text-muted-foreground">
                          Validation: {String(candidate.holdout_status)} ·{" "}
                          {String(
                            (
                              (
                                candidate.holdout_validation as
                                  Record<string, unknown> | undefined
                              )?.aggregate as
                                Record<string, unknown> | undefined
                            )?.window_count ?? 0,
                          )}{" "}
                          walk-forward windows
                        </p>
                      </div>
                    )}
                  {training && (
                    <p className="mt-2 text-xs text-muted-foreground">
                      Training return {pct(training.percentage_return)}.
                      Historical metrics are research evidence, not a forecast.
                    </p>
                  )}
                </article>
              );
            })}
          </div>
        </section>
      )}
      <section className="panel p-4" aria-labelledby="research-history-title">
        <h2 id="research-history-title">Previous cycles</h2>
        {cycles.length === 0 ? (
          <p className="mt-2 text-sm text-muted-foreground">
            No research cycles yet.
          </p>
        ) : (
          <ul className="mt-3 grid gap-2">
            {cycles.map((cycle) => (
              <li
                className="flex justify-between rounded-md border border-border/70 px-3 py-2 text-sm"
                key={cycle.run_id}
              >
                <span>
                  Cycle {cycle.run_id} · seed{" "}
                  {String(cycle.configuration.seed ?? "—")}
                </span>
                <span>
                  {cycle.status} · {cycle.results.candidates?.length ?? 0}{" "}
                  candidates
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </section>
  );
}
