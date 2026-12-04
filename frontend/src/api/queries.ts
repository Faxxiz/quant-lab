import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { fetchHealth } from "./health";
import {
  fetchCandles,
  fetchCoverage,
  fetchInstruments,
  fetchScanner,
  importHistory,
  type ImportRequest,
  type PriceBasis,
  type ScannerQuery,
  type ScannerResponse,
} from "./market-data";

export const queryKeys = {
  health: ["health"] as const,
  instruments: ["market-data", "instruments"] as const,
  coverage: ["market-data", "coverage"] as const,
  candles: (symbol: string, basis: PriceBasis) =>
    ["market-data", "candles", symbol, basis] as const,
  scanner: (selection: ScannerSelection) =>
    ["market-data", "scanner", selection] as const,
};

export type ScannerSelection = {
  symbol: string;
  basis: PriceBasis;
  options: Parameters<typeof fetchScanner>[2];
  query: ScannerQuery;
  refresh: number;
};

export type ScannerQueryData = {
  response: ScannerResponse;
  selection: ScannerSelection;
};

export function useHealthQuery(enabled = true) {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: ({ signal }) => fetchHealth(signal),
    enabled,
  });
}

export function useInstrumentsQuery() {
  return useQuery({
    queryKey: queryKeys.instruments,
    queryFn: ({ signal }) => fetchInstruments(signal),
  });
}

export function useCoverageQuery() {
  return useQuery({
    queryKey: queryKeys.coverage,
    queryFn: ({ signal }) => fetchCoverage(signal),
  });
}

export function useCandlesQuery(symbol: string, basis: PriceBasis) {
  return useQuery({
    queryKey: queryKeys.candles(symbol, basis),
    queryFn: ({ signal }) => fetchCandles(symbol, basis, signal),
    enabled: Boolean(symbol),
  });
}

export function useScannerQuery(selection: ScannerSelection, enabled = true) {
  return useQuery({
    queryKey: queryKeys.scanner(selection),
    queryFn: async ({ signal }): Promise<ScannerQueryData> => ({
      response: await fetchScanner(
        selection.symbol,
        selection.basis,
        selection.options,
        selection.query,
        signal,
      ),
      selection,
    }),
    enabled: enabled && Boolean(selection.symbol),
    placeholderData: (previousData) => previousData,
  });
}

export function useImportHistoryMutation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (request: ImportRequest) => importHistory(request),
    onSuccess: async (result) => {
      await Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.instruments }),
        client.invalidateQueries({ queryKey: queryKeys.coverage }),
        client.invalidateQueries({
          queryKey: ["market-data", "candles", result.symbol],
        }),
        client.invalidateQueries({
          queryKey: ["market-data", "scanner"],
          predicate: (query) => {
            const selection = query.queryKey[2] as ScannerSelection | undefined;
            return selection?.symbol === result.symbol;
          },
        }),
        client.invalidateQueries({
          queryKey: ["market-data", "scanner"],
          predicate: (query) => {
            const selection = query.queryKey[2] as ScannerSelection | undefined;
            return selection?.symbol === result.symbol;
          },
        }),
      ]);
    },
  });
}
