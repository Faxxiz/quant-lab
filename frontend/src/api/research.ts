export type SnapshotSummary = {
  snapshot_id: number;
  content_hash: string;
  candle_count: number;
  warning_count: number;
  instrument_ids: number[];
  start: string;
  end: string;
  interval: string;
  price_basis: "adjusted" | "unadjusted";
};

export type BacktestRun = {
  run_id: number;
  snapshot_id: number;
  strategy_id: number;
  strategy_revision: number;
  status: string;
  warnings: string[];
  validation_results: Record<string, unknown>;
  results: {
    initial_equity: number;
    final_equity: number;
    absolute_return: number;
    percentage_return: number;
    benchmark_final_equity: number;
    benchmark_percentage_return: number;
    maximum_drawdown: number;
    completed_trade_count: number;
    realized_pnl: number;
    win_rate: number | null;
    average_winning_trade: number | null;
    average_losing_trade: number | null;
    profit_factor: number | null;
    average_holding_period_bars: number | null;
    fees_paid: number;
    estimated_slippage_cost: number;
    price_basis_label: string;
    equity_curve: { date: string; equity: number }[];
    drawdown_curve: { date: string; drawdown: number }[];
    completed_trades: {
      entry_date: string;
      exit_date: string;
      quantity: number;
      entry_price: number;
      exit_price: number;
      entry_fee: number;
      exit_fee: number;
      estimated_slippage_cost: number;
      net_realized_pnl: number;
      holding_period_bars: number;
    }[];
    open_position: {
      entry_date: string;
      quantity: number;
      market_value: number;
      unrealized_pnl: number;
    } | null;
    unfilled_final_signal: "buy" | "sell" | null;
  };
};

export type AgentCycle = {
  run_id: number;
  status:
    "created" | "queued" | "running" | "completed" | "failed" | "cancelled";
  configuration: Record<string, unknown>;
  warnings: string[];
  results: {
    phase?: string;
    seed?: number;
    candidates?: Record<string, unknown>[];
    selected_candidate?: string | null;
    boundaries?: Record<string, string[]>;
    data_warnings?: string[];
    error?: string;
    [key: string]: unknown;
  };
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    let message = `Research API returned HTTP ${response.status}.`;
    try {
      const body: unknown = await response.json();
      if (typeof body === "object" && body !== null && "detail" in body) {
        message =
          typeof body.detail === "string"
            ? body.detail
            : JSON.stringify(body.detail);
      }
    } catch {
      /* use status message */
    }
    throw new Error(message);
  }
  return response.json() as Promise<T>;
}

export const fetchSnapshots = (signal?: AbortSignal) =>
  request<SnapshotSummary[]>("/api/research/datasets/snapshots?limit=500", {
    signal,
  });
export const fetchResearchRuns = (signal?: AbortSignal) =>
  request<BacktestRun[]>("/api/research/runs?limit=100", { signal });
export const startAgentCycle = (seed = 17) =>
  request<AgentCycle>("/api/research/agent/cycles", {
    method: "POST",
    body: JSON.stringify({ seed }),
  });
export const cancelAgentCycle = (runId: number) =>
  request<AgentCycle>(`/api/research/agent/cycles/${runId}/cancel`, {
    method: "POST",
  });
export const fetchAgentCycles = (signal?: AbortSignal) =>
  request<AgentCycle[]>("/api/research/runs?limit=100", { signal }).then(
    (runs) =>
      runs.filter((run) => run.configuration.kind === "autonomous_agent"),
  );
export const createBacktest = (payload: {
  snapshot_id: number;
  strategy_id: number;
  strategy_revision: number;
  configuration: {
    initial_capital: number;
    sizing_mode: "fixed_quantity" | "equity_fraction";
    sizing_value: number;
    fee_bps: number;
    slippage_bps: number;
    quantity_precision: number;
  };
}) =>
  request<BacktestRun>("/api/research/backtests", {
    method: "POST",
    body: JSON.stringify(payload),
  });
