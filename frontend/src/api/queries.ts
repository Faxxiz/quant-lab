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
  candles: (instrumentId: number | null, basis: PriceBasis) =>
    ["market-data", "candles", instrumentId, basis] as const,
  scanner: (selection: ScannerSelection) =>
    ["market-data", "scanner", selection] as const,
};

export type ScannerSelection = {
  instrumentId: number;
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

export function useCandlesQuery(
  instrumentId: number | null,
  basis: PriceBasis,
) {
  return useQuery({
    queryKey: queryKeys.candles(instrumentId, basis),
    queryFn: ({ signal }) => fetchCandles(instrumentId ?? 0, basis, signal),
    enabled: instrumentId !== null,
  });
}

export function useScannerQuery(selection: ScannerSelection, enabled = true) {
  return useQuery({
    queryKey: queryKeys.scanner(selection),
    queryFn: async ({ signal }): Promise<ScannerQueryData> => ({
      response: await fetchScanner(
        selection.instrumentId,
        selection.basis,
        selection.options,
        selection.query,
        signal,
      ),
      selection,
    }),
    enabled: enabled && selection.instrumentId > 0,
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
          queryKey: ["market-data", "candles", result.instrument_id],
        }),
        client.invalidateQueries({
          queryKey: ["market-data", "scanner"],
          predicate: (query) => {
            const selection = query.queryKey[2] as ScannerSelection | undefined;
            return selection?.instrumentId === result.instrument_id;
          },
        }),
      ]);
    },
  });
}

import {
  archiveStrategy,
  createStrategy,
  fetchStrategies,
  updateStrategy,
  type StrategyPayload,
} from "./strategies";

export const strategyQueryKey = ["strategies"] as const;
export function useStrategiesQuery() {
  return useQuery({
    queryKey: strategyQueryKey,
    queryFn: ({ signal }) => fetchStrategies(signal),
  });
}
export function useCreateStrategyMutation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: createStrategy,
    onSuccess: () => client.invalidateQueries({ queryKey: strategyQueryKey }),
  });
}
export function useUpdateStrategyMutation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      revision,
      payload,
    }: {
      id: number;
      revision: number;
      payload: StrategyPayload;
    }) => updateStrategy(id, revision, payload),
    onSuccess: () => client.invalidateQueries({ queryKey: strategyQueryKey }),
  });
}
export function useArchiveStrategyMutation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: archiveStrategy,
    onSuccess: () => client.invalidateQueries({ queryKey: strategyQueryKey }),
  });
}
