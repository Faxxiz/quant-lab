import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { server } from "../test/server";
import { ResearchAgentPage } from "./ResearchAgentPage";

describe("ResearchAgentPage", () => {
  beforeEach(() => {
    server.resetHandlers();
  });

  it("starts a cycle without asking the user to configure a strategy", async () => {
    let cycle: Record<string, unknown> | null = null;
    server.use(
      http.get("/api/research/runs", () =>
        HttpResponse.json(cycle ? [cycle] : []),
      ),
      http.post("/api/research/agent/cycles", () => {
        cycle = {
          run_id: 31,
          status: "queued",
          configuration: { kind: "autonomous_agent", seed: 17 },
          warnings: [],
          results: { phase: "starting", candidates: [] },
        };
        return HttpResponse.json(cycle, { status: 202 });
      }),
    );

    render(<ResearchAgentPage />);
    expect(await screen.findByText("Agent idle")).toBeTruthy();
    fireEvent.click(
      screen.getByRole("button", { name: "Start research cycle" }),
    );

    await waitFor(() =>
      expect(screen.getByText("Cycle 31: queued")).toBeTruthy(),
    );
    expect(screen.getByRole("button", { name: "Cancel cycle" })).toBeTruthy();
    expect(screen.getByText("Seed: 17")).toBeTruthy();
  });
});
