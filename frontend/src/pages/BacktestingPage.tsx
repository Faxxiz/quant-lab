import { useEffect, useMemo, useState } from "react";
import {
  createBacktest,
  fetchResearchRuns,
  fetchSnapshots,
  type BacktestRun,
  type SnapshotSummary,
} from "../api/research";
import { fetchStrategies } from "../api/strategies";
import type { Strategy } from "../api/strategies";
import { Button } from "../components/ui/ActionButton";
import { Input } from "../components/ui/input";
import { Notice } from "../components/ui/Notice";
import { SelectField } from "../components/forms/SelectField";

function Chart({
  title,
  points,
  valueKey,
  percent = false,
}: {
  title: string;
  points: { date: string; [key: string]: string | number }[];
  valueKey: string;
  percent?: boolean;
}) {
  if (!points.length)
    return (
      <section className="rounded-xl border border-border p-4">
        <h3>{title}</h3>
        <p className="text-sm text-muted-foreground">No series available.</p>
      </section>
    );
  const values = points.map((p) => Number(p[valueKey]));
  const low = Math.min(...values);
  const high = Math.max(...values);
  const spread = high - low || 1;
  const coords = values
    .map(
      (value, i) =>
        `${values.length < 2 ? 50 : 8 + (i / (values.length - 1)) * 84},${88 - ((value - low) / spread) * 76}`,
    )
    .join(" ");
  return (
    <section className="rounded-xl border border-border bg-card p-4">
      <h3 className="mb-2 font-semibold">{title}</h3>
      <svg
        viewBox="0 0 100 100"
        role="img"
        aria-label={`${title} chart`}
        className="h-48 w-full overflow-visible"
      >
        <line
          x1="8"
          x2="92"
          y1="88"
          y2="88"
          stroke="currentColor"
          opacity=".18"
        />
        <polyline
          points={coords}
          fill="none"
          stroke="currentColor"
          strokeWidth="1.7"
          vectorEffect="non-scaling-stroke"
          className="text-primary"
        />
      </svg>
      <div className="flex justify-between text-xs text-muted-foreground">
        <span>{points[0].date}</span>
        <span>
          {percent
            ? `${(low * 100).toFixed(2)}% – ${(high * 100).toFixed(2)}%`
            : `${low.toFixed(2)} – ${high.toFixed(2)}`}
        </span>
        <span>{points.at(-1)?.date}</span>
      </div>
    </section>
  );
}

const money = (value: number | null) =>
  value === null
    ? "—"
    : new Intl.NumberFormat(undefined, {
        style: "currency",
        currency: "USD",
      }).format(value);
const pct = (value: number | null) =>
  value === null ? "—" : `${(value * 100).toFixed(2)}%`;
const hasBacktestResults = (run: BacktestRun) =>
  typeof run.results?.final_equity === "number";

export function BacktestingPage() {
  const [snapshots, setSnapshots] = useState<SnapshotSummary[]>([]);
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [runs, setRuns] = useState<BacktestRun[]>([]);
  const [snapshotId, setSnapshotId] = useState("");
  const [strategyKey, setStrategyKey] = useState("");
  const [initialCapital, setInitialCapital] = useState("10000");
  const [sizingMode, setSizingMode] = useState<
    "equity_fraction" | "fixed_quantity"
  >("equity_fraction");
  const [sizingValue, setSizingValue] = useState("0.95");
  const [feeBps, setFeeBps] = useState("1");
  const [slippageBps, setSlippageBps] = useState("5");
  const [precision, setPrecision] = useState("6");
  const [selectedRunId, setSelectedRunId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      fetchSnapshots(controller.signal),
      fetchStrategies(controller.signal),
      fetchResearchRuns(controller.signal),
    ])
      .then(([snapshotData, strategyData, runData]) => {
        const backtestRuns = runData.filter(hasBacktestResults);
        setSnapshots(snapshotData);
        setStrategies(strategyData);
        setRuns(backtestRuns);
        if (snapshotData[0]) setSnapshotId(String(snapshotData[0].snapshot_id));
        const long = strategyData.find(
          (item) =>
            item.definition.direction === "long" &&
            item.definition.interval === "1d",
        );
        if (long)
          setStrategyKey(`${long.strategy_id}:${long.current_revision}`);
        if (backtestRuns[0]) setSelectedRunId(backtestRuns[0].run_id);
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted)
          setError(
            reason instanceof Error
              ? reason.message
              : "Could not load research data.",
          );
      })
      .finally(() => setLoading(false));
    return () => controller.abort();
  }, []);
  const eligible = strategies.filter(
    (item) =>
      item.status === "active" &&
      item.definition.direction === "long" &&
      item.definition.interval === "1d",
  );
  const chosenSnapshot = snapshots.find(
    (item) => String(item.snapshot_id) === snapshotId,
  );
  const chosenStrategy = eligible.find(
    (item) => `${item.strategy_id}:${item.current_revision}` === strategyKey,
  );
  const selectedRun = useMemo(
    () => runs.find((item) => item.run_id === selectedRunId) ?? null,
    [runs, selectedRunId],
  );
  const run = async () => {
    setError("");
    if (!chosenSnapshot || !chosenStrategy) {
      setError("Choose a daily snapshot and an active long-only strategy.");
      return;
    }
    if (chosenSnapshot.instrument_ids.length !== 1) {
      setError("Choose a snapshot containing exactly one instrument.");
      return;
    }
    if (
      chosenSnapshot.interval !== "1d" ||
      chosenSnapshot.price_basis !== chosenStrategy.definition.price_basis
    ) {
      setError(
        "Snapshot interval and price basis must match the selected strategy.",
      );
      return;
    }
    const values = [
      initialCapital,
      sizingValue,
      feeBps,
      slippageBps,
      precision,
    ].map(Number);
    if (
      values.some((value) => !Number.isFinite(value)) ||
      values[0] <= 0 ||
      values[1] <= 0 ||
      values[2] < 0 ||
      values[3] < 0 ||
      values[4] < 0 ||
      !Number.isInteger(values[4]) ||
      values[4] > 8 ||
      (sizingMode === "equity_fraction" && values[1] > 1)
    ) {
      setError(
        "Enter finite settings; capital and sizing must be positive, costs non-negative, and precision 0–8.",
      );
      return;
    }
    setBusy(true);
    try {
      const created = await createBacktest({
        snapshot_id: chosenSnapshot.snapshot_id,
        strategy_id: chosenStrategy.strategy_id,
        strategy_revision: chosenStrategy.current_revision,
        configuration: {
          initial_capital: values[0],
          sizing_mode: sizingMode,
          sizing_value: values[1],
          fee_bps: values[2],
          slippage_bps: values[3],
          quantity_precision: values[4],
        },
      });
      setRuns((current) => [created, ...current]);
      setSelectedRunId(created.run_id);
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Backtest could not be completed.",
      );
    } finally {
      setBusy(false);
    }
  };
  if (loading)
    return (
      <div className="loading-state" role="status">
        Loading backtest workspace…
      </div>
    );
  return (
    <div className="strategy-workspace grid gap-6">
      <header className="page-heading">
        <div>
          <p className="eyebrow">Research workspace</p>
          <h1>Backtesting</h1>
          <p className="upcoming-copy">
            Run deterministic daily-bar simulations from immutable snapshots and
            exact strategy revisions.
          </p>
        </div>
      </header>
      {error && <Notice tone="error">{error}</Notice>}
      {!snapshots.length && (
        <Notice tone="info">
          No dataset snapshots yet. Create one in Research before launching a
          backtest.
        </Notice>
      )}
      <section className="grid gap-4 rounded-xl border border-border bg-card p-5">
        <h2 className="text-lg font-semibold">New backtest</h2>
        <div className="grid gap-4 md:grid-cols-2">
          <SelectField
            label="Dataset snapshot"
            value={snapshotId}
            options={snapshots.map((s) => ({
              value: String(s.snapshot_id),
              label: `#${s.snapshot_id} · ${s.instrument_ids.length} instrument · ${s.start} – ${s.end} · ${s.price_basis}`,
            }))}
            onValueChange={setSnapshotId}
          />
          <SelectField
            label="Strategy revision"
            value={strategyKey}
            options={eligible.map((s) => ({
              value: `${s.strategy_id}:${s.current_revision}`,
              label: `${s.name} · revision ${s.current_revision} · ${s.definition.price_basis}`,
            }))}
            onValueChange={setStrategyKey}
          />
          <label className="strategy-field">
            Initial capital
            <Input
              type="number"
              min="0"
              step="any"
              value={initialCapital}
              onChange={(e) => setInitialCapital(e.target.value)}
            />
          </label>
          <SelectField
            label="Position sizing"
            value={sizingMode}
            options={[
              { value: "equity_fraction", label: "Fraction of equity" },
              { value: "fixed_quantity", label: "Fixed quantity" },
            ]}
            onValueChange={(v) => setSizingMode(v as typeof sizingMode)}
          />
          <label className="strategy-field">
            {sizingMode === "equity_fraction"
              ? "Equity fraction (max 1.0)"
              : "Fixed quantity"}
            <Input
              type="number"
              min="0"
              step="any"
              value={sizingValue}
              onChange={(e) => setSizingValue(e.target.value)}
            />
          </label>
          <label className="strategy-field">
            Fee (basis points, each side)
            <Input
              type="number"
              min="0"
              step="any"
              value={feeBps}
              onChange={(e) => setFeeBps(e.target.value)}
            />
          </label>
          <label className="strategy-field">
            Slippage (basis points, each side)
            <Input
              type="number"
              min="0"
              max="9999.99"
              step="any"
              value={slippageBps}
              onChange={(e) => setSlippageBps(e.target.value)}
            />
          </label>
          <label className="strategy-field">
            Quantity decimal places (0–8)
            <Input
              type="number"
              min="0"
              max="8"
              step="1"
              value={precision}
              onChange={(e) => setPrecision(e.target.value)}
            />
          </label>
        </div>
        {chosenSnapshot?.price_basis === "adjusted" && (
          <Notice tone="info">
            Adjusted-price simulation: adjusted OHLC may not represent
            executable historical market prices.
          </Notice>
        )}
        <div>
          <Button
            disabled={busy || !snapshots.length || !eligible.length}
            onClick={run}
          >
            {busy ? "Running…" : "Run backtest"}
          </Button>
        </div>
      </section>
      <section className="grid gap-4 rounded-xl border border-border bg-card p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold">Research runs</h2>
          <SelectField
            label="Run"
            value={selectedRunId ? String(selectedRunId) : ""}
            options={runs.map((r) => ({
              value: String(r.run_id),
              label: `Run #${r.run_id} · ${r.status} · snapshot #${r.snapshot_id}`,
            }))}
            onValueChange={(v) => setSelectedRunId(Number(v))}
          />
        </div>
        {!selectedRun ? (
          <p className="text-sm text-muted-foreground">No backtest runs yet.</p>
        ) : (
          <>
            <p className="text-sm text-muted-foreground">
              Run #{selectedRun.run_id} · {selectedRun.status} · strategy{" "}
              {selectedRun.strategy_id} revision {selectedRun.strategy_revision}{" "}
              · snapshot #{selectedRun.snapshot_id}
            </p>
            {selectedRun.warnings.map((warning) => (
              <Notice key={warning} tone="info">
                {warning}
              </Notice>
            ))}
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {[
                ["Final equity", money(selectedRun.results.final_equity)],
                ["Return", pct(selectedRun.results.percentage_return)],
                [
                  "Buy & hold",
                  pct(selectedRun.results.benchmark_percentage_return),
                ],
                ["Max drawdown", pct(selectedRun.results.maximum_drawdown)],
                [
                  "Completed trades",
                  String(selectedRun.results.completed_trade_count),
                ],
                ["Win rate", pct(selectedRun.results.win_rate)],
                [
                  "Profit factor",
                  selectedRun.results.profit_factor === null
                    ? "—"
                    : selectedRun.results.profit_factor.toFixed(2),
                ],
                [
                  "Fees / slippage",
                  `${money(selectedRun.results.fees_paid)} / ${money(selectedRun.results.estimated_slippage_cost)}`,
                ],
                ["Realized P&L", money(selectedRun.results.realized_pnl)],
              ].map(([label, value]) => (
                <div
                  key={label}
                  className="rounded-lg border border-border p-3"
                >
                  <p className="text-xs text-muted-foreground">{label}</p>
                  <p className="mt-1 font-semibold">{value}</p>
                </div>
              ))}
            </div>
            <p className="text-xs text-muted-foreground">
              {selectedRun.results.price_basis_label}.{" "}
              {selectedRun.results.average_holding_period_bars === null
                ? "No completed-trade holding period."
                : `Average holding period: ${selectedRun.results.average_holding_period_bars.toFixed(1)} observed bars.`}
            </p>
            <div className="grid gap-4 lg:grid-cols-2">
              <Chart
                title="Equity curve"
                points={selectedRun.results.equity_curve}
                valueKey="equity"
              />
              <Chart
                title="Drawdown curve"
                points={selectedRun.results.drawdown_curve}
                valueKey="drawdown"
                percent
              />
            </div>
            {selectedRun.results.unfilled_final_signal && (
              <Notice tone="info">
                Unfilled final signal:{" "}
                {selectedRun.results.unfilled_final_signal}. No candle remained
                for execution.
              </Notice>
            )}
            {selectedRun.results.open_position && (
              <div className="rounded-lg border border-border p-4">
                <h3 className="font-semibold">Open position</h3>
                <p>
                  Entered {selectedRun.results.open_position.entry_date} ·
                  quantity {selectedRun.results.open_position.quantity} · market
                  value {money(selectedRun.results.open_position.market_value)}{" "}
                  · unrealized P&amp;L{" "}
                  {money(selectedRun.results.open_position.unrealized_pnl)}
                </p>
              </div>
            )}
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <caption className="mb-2 text-left font-semibold">
                  Completed trades
                </caption>
                <thead>
                  <tr className="border-b border-border text-muted-foreground">
                    <th className="p-2">Entry</th>
                    <th className="p-2">Entry price</th>
                    <th className="p-2">Exit</th>
                    <th className="p-2">Exit price</th>
                    <th className="p-2">Quantity</th>
                    <th className="p-2">Net P&amp;L</th>
                    <th className="p-2">Observed bars</th>
                  </tr>
                </thead>
                <tbody>
                  {selectedRun.results.completed_trades.map((trade, i) => (
                    <tr
                      key={`${trade.entry_date}-${i}`}
                      className="border-b border-border/60"
                    >
                      <td className="p-2">{trade.entry_date}</td>
                      <td className="p-2">{trade.entry_price}</td>
                      <td className="p-2">{trade.exit_date}</td>
                      <td className="p-2">{trade.exit_price}</td>
                      <td className="p-2">{trade.quantity}</td>
                      <td className="p-2">{money(trade.net_realized_pnl)}</td>
                      <td className="p-2">{trade.holding_period_bars}</td>
                    </tr>
                  ))}
                  {!selectedRun.results.completed_trades.length && (
                    <tr>
                      <td className="p-2 text-muted-foreground" colSpan={7}>
                        No completed trades.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
