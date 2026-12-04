import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { fetchInstruments, fetchScanner } from "./market-data";
import { server } from "../test/server";
import { instrument } from "../test/fixtures";

describe("market data API contract", () => {
  it("validates successful response payloads", async () => {
    server.use(
      http.get("*/api/data/instruments", () => HttpResponse.json([instrument])),
    );

    await expect(fetchInstruments()).resolves.toEqual([instrument]);
  });

  it("rejects malformed success payloads", async () => {
    server.use(
      http.get("*/api/data/instruments", () =>
        HttpResponse.json([{ symbol: "INVALID" }]),
      ),
    );

    await expect(fetchInstruments()).rejects.toThrow(
      "unexpected instruments response",
    );
  });

  it("reports backend detail on HTTP errors and preserves cancellation", async () => {
    server.use(
      http.get("*/api/data/instruments", () =>
        HttpResponse.json(
          { detail: "Instrument store unavailable" },
          { status: 503 },
        ),
      ),
    );
    await expect(fetchInstruments()).rejects.toThrow(
      "Instrument store unavailable",
    );

    const controller = new AbortController();
    controller.abort();
    await expect(fetchInstruments(controller.signal)).rejects.toMatchObject({
      name: "AbortError",
    });
  });

  it("turns network failures into a useful local API message", async () => {
    server.use(http.get("*/api/data/instruments", () => HttpResponse.error()));
    await expect(fetchInstruments()).rejects.toThrow(
      "Could not reach the market data API.",
    );
  });

  it("rejects an invalid scanner response instead of trusting server JSON", async () => {
    server.use(
      http.get("*/api/data/scanner", () => HttpResponse.json({ instrument })),
    );
    await expect(
      fetchScanner(
        "TEST",
        "adjusted",
        {
          include_sma: true,
          include_ema: true,
          include_rsi: true,
          include_macd: true,
          sma_period: 20,
          ema_period: 20,
          rsi_period: 14,
          macd_fast_period: 12,
          macd_slow_period: 26,
          macd_signal_period: 9,
        },
        {
          start: "",
          end: "",
          sort_by: "date",
          sort_direction: "desc",
          page: 1,
          page_size: 50,
        },
      ),
    ).rejects.toThrow("unexpected scanner response");
  });
});
