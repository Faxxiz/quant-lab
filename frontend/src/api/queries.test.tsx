import { http, HttpResponse, delay } from "msw";
import { renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  queryKeys,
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
  });
});
