import { http, HttpResponse, delay } from "msw";
import { renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  queryKeys,
  type ScannerSelection,
  useImportHistoryMutation,
  useInstrumentsQuery,
} from "./queries";
import { createQueryWrapper } from "../test/query-test-utils";
import { instrument } from "../test/fixtures";
import { server } from "../test/server";

describe("server state queries", () => {
  it("deduplicates concurrent consumers of the same key", async () => {
    let calls = 0;
    server.use(
      http.get("*/api/data/instruments", async () => {
        calls += 1;
        await delay(30);
        return HttpResponse.json([instrument]);
      }),
    );
    const { Wrapper } = createQueryWrapper();
    const first = renderHook(() => useInstrumentsQuery(), { wrapper: Wrapper });
    const second = renderHook(() => useInstrumentsQuery(), {
      wrapper: Wrapper,
    });

    await waitFor(() =>
      expect(first.result.current.data).toEqual([instrument]),
    );
    await waitFor(() =>
      expect(second.result.current.data).toEqual([instrument]),
    );
    expect(calls).toBe(1);
  });

  it("invalidates market data after a successful import", async () => {
    server.use(
      http.post("*/api/data/import", () =>
        HttpResponse.json({
          instrument_id: 1,
          symbol: "TEST",
          interval: "1d",
          requested_start: "2026-01-01",
          requested_end: "2026-01-02",
          candles_received: 2,
          candles_inserted: 2,
          candles_updated: 0,
          candles_unchanged: 0,
          source: "stub",
          price_basis: "adjusted",
          imported_at: "2026-01-02T00:00:00Z",
          import_id: 1,
          provider_symbol: "TEST",
          provider_parameters: null,
        }),
      ),
    );
    const { client, Wrapper } = createQueryWrapper();
    client.setQueryData(queryKeys.coverage, {
      instrument_count: 0,
      candle_count: 0,
      datasets: [],
      instruments_without_data: [],
      checks: [],
    });
    client.setQueryData(queryKeys.health, {
      status: "ok",
      service: "quant-lab-api",
    });
    const scannerSelection = (
      symbol: string,
      instrumentId: number,
    ): ScannerSelection => ({
      instrumentId,
      symbol,
      basis: "adjusted",
      options: {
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
      query: {
        start: "",
        end: "",
        sort_by: "date",
        sort_direction: "desc",
        page: 1,
        page_size: 50,
      },
      refresh: 0,
    });
    const importedScannerKey = queryKeys.scanner(scannerSelection("TEST", 1));
    const unrelatedScannerKey = queryKeys.scanner(scannerSelection("TEST", 2));
    const importedCandlesKey = queryKeys.candles(1, "adjusted");
    const unrelatedCandlesKey = queryKeys.candles(2, "adjusted");
    client.setQueryData(importedScannerKey, { response: "old-test-data" });
    client.setQueryData(unrelatedScannerKey, {
      response: "other-instrument-data",
    });
    client.setQueryData(importedCandlesKey, []);
    client.setQueryData(unrelatedCandlesKey, []);
    const hook = renderHook(() => useImportHistoryMutation(), {
      wrapper: Wrapper,
    });
    await hook.result.current.mutateAsync({
      symbol: "TEST",
      asset_type: "stock",
      start: "2026-01-01",
      end: "2026-01-02",
      interval: "1d",
    });
    expect(client.getQueryState(queryKeys.coverage)?.isInvalidated).toBe(true);
    expect(client.getQueryState(queryKeys.health)?.isInvalidated).toBe(false);
    expect(client.getQueryState(importedScannerKey)?.isInvalidated).toBe(true);
    expect(client.getQueryState(unrelatedScannerKey)?.isInvalidated).toBe(
      false,
    );
    expect(client.getQueryState(importedCandlesKey)?.isInvalidated).toBe(true);
    expect(client.getQueryState(unrelatedCandlesKey)?.isInvalidated).toBe(
      false,
    );
  });
});
