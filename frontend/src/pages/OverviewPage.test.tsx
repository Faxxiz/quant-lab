import { fireEvent, render, screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "../test/server";
import { OverviewPage } from "./OverviewPage";

describe("OverviewPage", () => {
  beforeEach(() => server.resetHandlers());

  it("explains empty workspace state and links to the next actions", async () => {
    server.use(
      http.get("/api/research/runs", () => HttpResponse.json([])),
      http.get("/api/paper-trading/sessions", () => HttpResponse.json([])),
      http.get("/api/paper-trading/market-data-status", () =>
        HttpResponse.json({}),
      ),
      http.get("/api/data/coverage", () =>
        HttpResponse.json({
          instrument_count: 0,
          candle_count: 0,
          datasets: [],
          instruments_without_data: [],
          checks: [],
        }),
      ),
    );
    const navigate = vi.fn();
    render(<OverviewPage onNavigate={navigate} />);

    expect(await screen.findByText("No research cycle yet")).toBeTruthy();
    expect(screen.getByText(/No daily data stored/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Open research" }));
    expect(navigate).toHaveBeenCalledWith("Research");
  });

  it("shows an API error after loading fails", async () => {
    server.use(
      http.get("/api/research/runs", () =>
        HttpResponse.json({ detail: "offline" }, { status: 503 }),
      ),
    );
    render(<OverviewPage onNavigate={vi.fn()} />);
    expect(await screen.findByText(/offline|HTTP 503/)).toBeTruthy();
  });
});
