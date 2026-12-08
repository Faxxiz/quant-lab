import { useCallback, useEffect, useMemo, useState } from "react";
import {
  controlPaperSession,
  fetchAgentCycles,
  fetchPaperSessions,
  fetchPaperMarketDataStatus,
  startPaperSession,
  type AgentCycle,
  type PaperSession,
  type MarketDataOperations,
} from "../api/research";
import { Button } from "../components/ui/ActionButton";
import { Notice } from "../components/ui/Notice";

type CandidateChoice = { run: AgentCycle; candidate: Record<string, unknown> };

export function PaperTradingPage() {
  const [cycles, setCycles] = useState<AgentCycle[]>([]);
  const [sessions, setSessions] = useState<PaperSession[]>([]);
  const [dataStatus, setDataStatus] = useState<MarketDataOperations>({});
  const [selected, setSelected] = useState("");
  const [capital, setCapital] = useState("10000");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [nextCycles, nextSessions, nextDataStatus] = await Promise.all([
        fetchAgentCycles(),
        fetchPaperSessions(),
        fetchPaperMarketDataStatus(),
      ]);
      setCycles(nextCycles);
      setSessions(nextSessions);
      setDataStatus(nextDataStatus);
      setError("");
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Could not load paper sessions.",
      );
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

  const candidates = useMemo<CandidateChoice[]>(
    () =>
      cycles.flatMap((run) =>
        run.status === "completed"
          ? (run.results.candidates ?? [])
              .filter(
                (candidate) =>
                  candidate.lifecycle === "validated" &&
                  candidate.holdout_status === "sufficient_evidence",
              )
              .map((candidate) => ({ run, candidate }))
          : [],
      ),
    [cycles],
  );
  const selectedKey = (choice: CandidateChoice) =>
    `${choice.run.run_id}:${String(choice.candidate.candidate_id)}`;
  const chosen = candidates.find((choice) => selectedKey(choice) === selected);

  async function activate() {
    if (!chosen) return;
    setBusy(true);
    setError("");
    try {
      await startPaperSession({
        research_run_id: chosen.run.run_id,
        candidate_id: String(chosen.candidate.candidate_id),
        initial_capital: Number(capital),
        fee_bps: 5,
        slippage_bps: 5,
        max_allocation: 0.95,
        max_exposure: 0.95,
      });
      setSelected("");
      await refresh();
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Could not start paper session.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function control(
    sessionId: string,
    action: "pause" | "resume" | "stop",
  ) {
    try {
      await controlPaperSession(sessionId, action);
      await refresh();
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "Session action failed.",
      );
    }
  }

  return (
    <section className="market-data-page" aria-labelledby="paper-title">
      <header className="page-heading">
        <p className="eyebrow">LOCAL FORWARD TESTING · SIMULATED ONLY</p>
        <h1 id="paper-title">Paper Trading</h1>
        <p>
          Validated research candidates run against newly imported daily
          candles. No broker connection or real orders.
        </p>
      </header>

      {error && <Notice tone="error">{error}</Notice>}

      <section className="panel p-4" aria-label="Start a paper trading session">
        <h2>Start session</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Choose a candidate that passed its holdout evidence checks. Strategy
          and execution rules are frozen from research.
        </p>
        {candidates.length === 0 ? (
          <p className="mt-3 text-sm">
            No validated candidate with sufficient evidence is available.
          </p>
        ) : (
          <div className="mt-3 grid gap-3 sm:grid-cols-[minmax(0,1fr)_12rem_auto]">
            <select
              aria-label="Validated candidate"
              value={selected}
              onChange={(event) => setSelected(event.target.value)}
            >
              <option value="">Select validated candidate</option>
              {candidates.map((choice) => (
                <option key={selectedKey(choice)} value={selectedKey(choice)}>
                  Cycle {choice.run.run_id} ·{" "}
                  {String(choice.candidate.candidate_id)}
                </option>
              ))}
            </select>
            <input
              aria-label={`Initial virtual capital${chosen?.run.results.instrument_currency ? ` (${chosen.run.results.instrument_currency})` : ""}`}
              type="number"
              min="1"
              value={capital}
              onChange={(event) => setCapital(event.target.value)}
            />
            <Button
              onClick={() => void activate()}
              disabled={
                !chosen ||
                !chosen.run.results.instrument_currency ||
                busy ||
                Number(capital) <= 0
              }
            >
              {busy ? "Starting…" : "Approve and start"}
            </Button>
          </div>
        )}

        {chosen && (
          <div className="mt-3 rounded border border-border/70 p-3 text-sm">
            <strong>{String(chosen.candidate.hypothesis)}</strong>
            <p>
              Validation: passed · Instrument{" "}
              {String(chosen.run.results.instrument_id ?? "—")} ·{" "}
              {String(
                chosen.run.results.instrument_currency ??
                  "Currency unavailable",
              )}{" "}
              · Daily data ·{" "}
              {String(
                (
                  chosen.candidate.dataset_requirements as
                    Record<string, unknown> | undefined
                )?.price_basis ?? "unknown",
              )}{" "}
              prices · 5 bps fees and slippage · 95% maximum allocation/exposure
            </p>
            <p className="text-muted-foreground">
              Research limits: holdout results do not permit profitability
              claims; candle completeness is unverified and missing sessions are
              not synthesized. Adjusted prices are simulation values where
              applicable.
            </p>
            {(chosen.run.results.data_warnings ?? []).map((warning, index) => (
              <p key={index} className="text-amber-700">
                Dataset warning: {warning}
              </p>
            ))}
          </div>
        )}
      </section>

      <section className="mt-5 grid gap-3" aria-label="Paper trading sessions">
        <h2>Sessions</h2>
        {sessions.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No paper sessions yet.
          </p>
        ) : (
          sessions.map((session) => (
            <SessionCard
              key={session.session_id}
              session={session}
              dataStatus={dataStatus[String(session.instrument_id)]}
              onControl={control}
            />
          ))
        )}
      </section>
    </section>
  );
}

function SessionCard({
  session,
  dataStatus,
  onControl,
}: {
  session: PaperSession;
  dataStatus?: MarketDataOperations[string];
  onControl: (
    sessionId: string,
    action: "pause" | "resume" | "stop",
  ) => Promise<void>;
}) {
  return (
    <article className="panel p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3>
            {session.session_id.slice(0, 8)} · {session.status}
          </h3>
          <p className="text-sm text-muted-foreground">
            Strategy {session.strategy_id} revision {session.strategy_revision}{" "}
            · Instrument {session.instrument_id} · {session.price_basis}
          </p>
        </div>
        <div className="flex gap-2">
          {session.status === "active" && (
            <Button
              variant="secondary"
              onClick={() => void onControl(session.session_id, "pause")}
            >
              Pause
            </Button>
          )}
          {session.status === "paused" && (
            <Button
              variant="secondary"
              onClick={() => void onControl(session.session_id, "resume")}
            >
              Resume
            </Button>
          )}
          {["active", "paused", "error"].includes(session.status) && (
            <Button
              variant="secondary"
              onClick={() => void onControl(session.session_id, "stop")}
            >
              Stop
            </Button>
          )}
        </div>
      </div>

      <div className="mt-3 grid gap-2 text-sm sm:grid-cols-4">
        <span>
          Initial: {session.initial_capital.toFixed(2)} {session.currency}
        </span>
        <span>
          Equity: {session.equity.toFixed(2)} {session.currency}
        </span>
        <span>
          Cash: {session.cash.toFixed(2)} {session.currency}
        </span>
        <span>
          Return:{" "}
          {((session.equity / session.initial_capital - 1) * 100).toFixed(2)}%
        </span>
        <span>Realized P&amp;L: {session.realized_pnl.toFixed(2)}</span>
        <span>Unrealized P&amp;L: {session.unrealized_pnl.toFixed(2)}</span>
        <span>Open quantity: {session.quantity}</span>
        <span>Fees: {session.fees.toFixed(2)}</span>
        <span>Slippage: {session.slippage.toFixed(2)}</span>
        <span>Drawdown: {(session.drawdown * 100).toFixed(2)}%</span>
        <span>Last candle: {session.last_date ?? "—"}</span>
        <span>Updated: {session.last_success_at ?? "—"}</span>
      </div>

      {session.status === "active" && (
        <div
          className="mt-3 rounded border border-border/70 p-3 text-sm"
          aria-label="Market data operations"
        >
          <strong>
            {session.last_date &&
            dataStatus?.latest_candle_date &&
            session.last_date < dataStatus.latest_candle_date
              ? "Processing new data"
              : dataStatus?.status === "fetching" ||
                  dataStatus?.status === "retrying"
                ? "Checking for new market data"
                : "Waiting for new market data"}
          </strong>
          <p>
            Latest candle:{" "}
            {dataStatus?.latest_candle_date ?? session.last_date ?? "Unknown"}
          </p>
          <p>
            Last successful update:{" "}
            {dataStatus?.last_success_at ?? "No automatic update yet"}
          </p>
          {dataStatus?.next_check_at && (
            <p>
              Next check: {new Date(dataStatus.next_check_at).toLocaleString()}
            </p>
          )}
          {dataStatus?.last_error && (
            <p className="text-destructive">
              {dataStatus.last_error} · retry {dataStatus.retry_count ?? 0}
            </p>
          )}
        </div>
      )}

      {session.pending_orders.length > 0 && (
        <p className="mt-3 text-sm">
          Pending orders:{" "}
          {session.pending_orders
            .map((order) => `${order.side} from ${order.date}`)
            .join(", ")}
        </p>
      )}
      <details className="mt-3">
        <summary className="cursor-pointer text-sm">
          Auditable execution history
        </summary>
        <ul className="mt-2 grid gap-1 text-xs">
          {session.events
            .filter((event) =>
              [
                "signal_generated",
                "order_placed",
                "fill_buy",
                "fill_sell",
                "processing_error",
              ].includes(event.event_type),
            )
            .map((event, index) => (
              <li key={`${event.event_type}-${event.candle_date}-${index}`}>
                {event.candle_date ?? "—"} ·{" "}
                {event.event_type.replaceAll("_", " ")} ·{" "}
                {JSON.stringify(event.payload)}
              </li>
            ))}
        </ul>
      </details>
      {session.error && <Notice tone="error">{session.error}</Notice>}
    </article>
  );
}
