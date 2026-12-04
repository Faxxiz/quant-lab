import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "../test/server";
import { BacktestingPage } from "./BacktestingPage";

const strategy = {
  strategy_id: 4,
  name: "Daily long",
  description: null,
  status: "active" as const,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
  current_revision: 2,
  definition: {
    definition_schema_version: 1,
    interval: "1d" as const,
    price_basis: "adjusted" as const,
    direction: "long" as const,
    entry: {
      logic: "all" as const,
      conditions: [
        {
          value: "close" as const,
          operator: "greater_than" as const,
          threshold: 1,
          parameters: {},
        },
      ],
    },
    exit: {
      logic: "all" as const,
      conditions: [
        {
          value: "close" as const,
          operator: "less_than" as const,
          threshold: 1,
          parameters: {},
        },
      ],
    },
  },
};

const snapshot = {
  snapshot_id: 7,
  content_hash: "f".repeat(64),
  candle_count: 20,
  warning_count: 1,
  instrument_ids: [1],
  start: "2026-01-01",
  end: "2026-01-20",
  interval: "1d",
  price_basis: "adjusted" as const,
};

const results = {
  initial_equity: 10000,
  final_equity: 11250,
  absolute_return: 1250,
  percentage_return: 0.125,
  benchmark_final_equity: 10500,
  benchmark_percentage_return: 0.05,
  maximum_drawdown: -0.08,
  completed_trade_count: 2,
  realized_pnl: 1250,
  win_rate: 0.5,
  average_winning_trade: 1500,
  average_losing_trade: -250,
  profit_factor: 6,
  average_holding_period_bars: 3,
  fees_paid: 12,
  estimated_slippage_cost: 20,
  price_basis_label: "adjusted research simulation",
  equity_curve: [
    { date: "2026-01-01", equity: 10000 },
    { date: "2026-01-20", equity: 11250 },
  ],
  drawdown_curve: [
    { date: "2026-01-01", drawdown: 0 },
    { date: "2026-01-20", drawdown: -0.08 },
  ],
  completed_trades: [
    {
      entry_date: "2026-01-04",
      exit_date: "2026-01-07",
      quantity: 2,
      entry_price: 100,
      exit_price: 850,
      entry_fee: 1,
      exit_fee: 2,
      estimated_slippage_cost: 3,
      net_realized_pnl: 1500,
      holding_period_bars: 4,
    },
  ],
  open_position: null,
  unfilled_final_signal: null,
};

describe("BacktestingPage", () => {
  it("launches against selected immutable inputs and renders chart-ready results", async () => {
    let posted: Record<string, unknown> | undefined;
    server.use(
      http.get("*/api/research/datasets/snapshots", () =>
        HttpResponse.json([snapshot]),
      ),
      http.get("*/api/strategies", () => HttpResponse.json([strategy])),
      http.get("*/api/research/runs", () =>
        HttpResponse.json([
          {
            run_id: 3,
            snapshot_id: 7,
            strategy_id: null,
            strategy_revision: null,
            status: "completed",
            warnings: [],
            validation_results: {},
            results: {},
          },
        ]),
      ),
      http.post("*/api/research/backtests", async ({ request }) => {
        posted = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({
          run_id: 12,
          snapshot_id: 7,
          strategy_id: 4,
          strategy_revision: 2,
          status: "completed",
          warnings: ["Session completeness is unverified."],
          validation_results: { snapshot_integrity: "verified" },
          results,
        });
      }),
    );
    render(<BacktestingPage />);

    fireEvent.click(
      await screen.findByRole("button", { name: "Run backtest" }),
    );

    expect(
      await screen.findByText(
        "Run #12 · completed · strategy 4 revision 2 · snapshot #7",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("$11,250.00")).toBeInTheDocument();
    expect(
      screen.getByRole("img", { name: "Equity curve chart" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("img", { name: "Drawdown curve chart" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "Adjusted-price simulation: adjusted OHLC may not represent executable historical market prices.",
      ),
    ).toBeInTheDocument();
    await waitFor(() => expect(posted?.strategy_revision).toBe(2));
    expect((posted?.configuration as Record<string, unknown>).fee_bps).toBe(1);
    expect(
      (posted?.configuration as Record<string, unknown>).slippage_bps,
    ).toBe(5);
  });

  it("blocks a strategy and snapshot price-basis mismatch before creating a run", async () => {
    let postCount = 0;
    server.use(
      http.get("*/api/research/datasets/snapshots", () =>
        HttpResponse.json([{ ...snapshot, price_basis: "unadjusted" }]),
      ),
      http.get("*/api/strategies", () => HttpResponse.json([strategy])),
      http.get("*/api/research/runs", () => HttpResponse.json([])),
      http.post("*/api/research/backtests", () => {
        postCount += 1;
        return HttpResponse.json({});
      }),
    );
    render(<BacktestingPage />);

    fireEvent.click(
      await screen.findByRole("button", { name: "Run backtest" }),
    );

    expect(
      await screen.findByText(
        "Snapshot interval and price basis must match the selected strategy.",
      ),
    ).toBeInTheDocument();
    expect(postCount).toBe(0);
  });
});
