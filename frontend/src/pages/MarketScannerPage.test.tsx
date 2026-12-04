import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { delay, http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { MarketScannerPage } from "./MarketScannerPage";
import { scannerResponse, instrument, otherInstrument } from "../test/fixtures";
import { createQueryClient } from "../test/query-test-utils";
import { server } from "../test/server";

function renderScanner() {
  const client = createQueryClient();
  return render(
    <QueryClientProvider client={client}>
      <MarketScannerPage />
    </QueryClientProvider>,
  );
}

function instrumentHandler() {
  return http.get("*/api/data/instruments", () =>
    HttpResponse.json([instrument, otherInstrument]),
  );
}

describe("Market Scanner", () => {
  it("keeps previous rows visible and labels their actual settings during parameter changes", async () => {
    const user = userEvent.setup();
    server.use(
      instrumentHandler(),
      http.get("*/api/data/scanner", async ({ request }) => {
        const url = new URL(request.url);
        const period = Number(url.searchParams.get("sma_period"));
        if (period === 21) await delay(250);
        return HttpResponse.json(scannerResponse(period));
      }),
    );
    renderScanner();

    expect(await screen.findByText("2026-01-02")).toBeInTheDocument();
    const results = screen.getByRole("region", { name: "Indicator results" });
    await user.click(
      screen.getByRole("button", { name: "Increase SMA Window period" }),
    );

    expect(
      await screen.findByText(/Showing previous results for TEST/),
    ).toBeInTheDocument();
    expect(screen.getByText("2026-01-02")).toBeInTheDocument();
    expect(
      within(results).getByRole("columnheader", { name: /SMA 20/ }),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(
        within(results).getByRole("columnheader", { name: /SMA 21/ }),
      ).toBeInTheDocument(),
    );
    expect(
      screen.queryByText(/Showing previous results/),
    ).not.toBeInTheDocument();
  });

  it("supports instrument search and selection, sort changes, and pagination", async () => {
    const user = userEvent.setup();
    const requests: {
      page: string;
      start: string;
      basis: string;
      sort: string;
    }[] = [];
    server.use(
      instrumentHandler(),
      http.get("*/api/data/scanner", ({ request }) => {
        const url = new URL(request.url);
        requests.push({
          page: url.searchParams.get("page") ?? "1",
          start: url.searchParams.get("start") ?? "",
          basis: url.searchParams.get("price_basis") ?? "",
          sort: url.searchParams.get("sort_by") ?? "",
        });
        const response = scannerResponse();
        const selected =
          url.searchParams.get("instrument_id") === "2"
            ? otherInstrument
            : instrument;
        response.instrument_id = selected.instrument_id;
        response.instrument = selected;
        response.price_basis = (url.searchParams.get("price_basis") ??
          "adjusted") as "adjusted" | "unadjusted";
        response.page = Number(url.searchParams.get("page") ?? 1);
        response.page_size = Number(url.searchParams.get("page_size") ?? 50);
        response.total_rows = 60;
        return HttpResponse.json(response);
      }),
    );
    renderScanner();
    expect(await screen.findByText("2026-01-02")).toBeInTheDocument();

    const search = screen.getByRole("combobox", { name: "Instrument" });
    await user.clear(search);
    await user.type(search, "OTHER");
    await user.click(await screen.findByRole("option", { name: /OTHER/ }));
    expect(
      await screen.findByRole("heading", { name: /OTHER/ }),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("combobox", { name: "Price basis" }));
    await user.click(await screen.findByRole("option", { name: "Unadjusted" }));
    await waitFor(() =>
      expect(requests.some((request) => request.basis === "unadjusted")).toBe(
        true,
      ),
    );

    await user.click(screen.getByRole("combobox", { name: "Sort by" }));
    await user.click(await screen.findByRole("option", { name: "Close" }));
    await user.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() =>
      expect(
        requests.some(
          (request) => request.page === "2" && request.sort === "close",
        ),
      ).toBe(true),
    );
    expect(screen.getByText("Page 2 of 2")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "From" }));
    await user.click(await screen.findByRole("button", { name: /^Today,/ }));
    await waitFor(() =>
      expect(
        requests.some((request) => request.start && request.page === "1"),
      ).toBe(true),
    );
  });
});
