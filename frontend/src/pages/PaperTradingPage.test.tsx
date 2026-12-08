import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { server } from "../test/server";
import { PaperTradingPage } from "./PaperTradingPage";

describe("PaperTradingPage", () => {
  beforeEach(() => server.resetHandlers());

  it("requires explicit approval and starts from a validated frozen candidate", async () => {
    let active = false;
    server.use(
      http.get("/api/research/runs", () =>
        HttpResponse.json([
          {
            run_id: 17,
            status: "completed",
            configuration: { kind: "autonomous_agent" },
            warnings: [],
            results: {
              instrument_id: 4,
              instrument_currency: "USD",
              candidates: [
                {
                  candidate_id: "17-candidate",
                  lifecycle: "validated",
                  holdout_status: "sufficient_evidence",
                  hypothesis: "Daily candidate",
                  dataset_requirements: { price_basis: "unadjusted" },
                },
              ],
            },
          },
        ]),
      ),
      http.get("/api/paper-trading/sessions", () =>
        HttpResponse.json(
          active
            ? [
                {
                  session_id: "session-123",
                  status: "active",
                  strategy_id: 2,
                  strategy_revision: 1,
                  instrument_id: 4,
                  price_basis: "unadjusted",
                  currency: "USD",
                  initial_capital: 10000,
                  cash: 10000,
                  quantity: 0,
                  equity: 10000,
                  realized_pnl: 0,
                  unrealized_pnl: 0,
                  fees: 0,
                  slippage: 0,
                  drawdown: 0,
                  last_date: null,
                  last_success_at: null,
                  error: null,
                  pending_orders: [],
                  events: [],
                },
              ]
            : [],
        ),
      ),
      http.get("/api/paper-trading/market-data-status", () =>
        HttpResponse.json({}),
      ),
      http.post("/api/paper-trading/sessions", async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>;
        expect(body.research_run_id).toBe(17);
        expect(body.candidate_id).toBe("17-candidate");
        active = true;
        return HttpResponse.json(
          { session_id: "session-123" },
          { status: 201 },
        );
      }),
    );

    render(<PaperTradingPage />);
    fireEvent.change(await screen.findByLabelText("Validated candidate"), {
      target: { value: "17:17-candidate" },
    });
    expect(screen.getByText(/Validation: passed/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Approve and start" }));
    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: /session-.*active/ }),
      ).toBeTruthy(),
    );
    expect(screen.getByText(/Equity:.*10000\.00\s+USD/)).toBeTruthy();
  });
});
