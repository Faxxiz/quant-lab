import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { createQueryClient } from "../test/query-test-utils";
import { server } from "../test/server";
import { StrategyLabPage } from "./StrategyLabPage";

function renderPage() {
  const client = createQueryClient();
  return render(
    <QueryClientProvider client={client}>
      <StrategyLabPage />
    </QueryClientProvider>,
  );
}

describe("Strategy Lab", () => {
  it("creates a strategy and reports its persisted revision", async () => {
    const user = userEvent.setup();
    let saved: Record<string, unknown> | null = null;
    server.use(
      http.get("*/api/strategies", () =>
        HttpResponse.json(saved ? [saved] : []),
      ),
      http.post("*/api/strategies", async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>;
        saved = {
          strategy_id: 1,
          name: body.name,
          description: body.description,
          definition: body.definition,
          status: "active",
          current_revision: 1,
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
        };
        return HttpResponse.json(saved, { status: 201 });
      }),
    );
    renderPage();
    await screen.findByText("No strategies yet. Create one to begin.");
    await user.type(screen.getByLabelText("Name"), "Momentum test");
    await user.click(screen.getByRole("button", { name: "Create strategy" }));
    await waitFor(() =>
      expect(screen.getByText("Momentum test")).toBeInTheDocument(),
    );
    expect(
      screen.getByText("Strategy saved as revision 1."),
    ).toBeInTheDocument();
  });

  it("shows server validation details and preserves the form", async () => {
    server.use(
      http.get("*/api/strategies", () => HttpResponse.json([])),
      http.post("*/api/strategies", () =>
        HttpResponse.json(
          {
            detail: [
              { loc: ["body", "definition", "entry"], msg: "invalid rule" },
            ],
          },
          { status: 422 },
        ),
      ),
    );
    renderPage();
    await screen.findByText("No strategies yet. Create one to begin.");
    fireEvent.change(screen.getByLabelText("Name"), {
      target: { value: "Bad rule" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create strategy" }));
    expect(await screen.findByText(/invalid rule/)).toBeInTheDocument();
    expect(screen.getByLabelText("Name")).toHaveValue("Bad rule");
  });
});
