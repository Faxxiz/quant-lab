import type { Instrument, ScannerResponse } from "../api/market-data";

export const instrument: Instrument = {
  symbol: "TEST",
  name: "Test Instrument",
  asset_type: "stock",
  exchange: "TEST",
  currency: "USD",
  provider_symbol: "TEST",
};

export const otherInstrument: Instrument = {
  ...instrument,
  symbol: "OTHER",
  name: "Other Instrument",
  provider_symbol: "OTHER",
};

export function scannerResponse(period = 20): ScannerResponse {
  return {
    instrument,
    interval: "1d",
    price_basis: "adjusted",
    parameters: {
      sma_period: period,
      ema_period: 20,
      rsi_period: 14,
      macd_fast_period: 12,
      macd_slow_period: 26,
      macd_signal_period: 9,
    },
    conventions: {
      ema: "SMA seed",
      rsi: "Wilder smoothing",
      macd: "Fast EMA minus slow EMA",
      missing_values: "Warm-up values are null",
    },
    rows: [
      {
        date: "2026-01-02",
        close: 100,
        sma: period,
        ema: 100,
        rsi: 50,
        macd: 1,
        macd_signal: 0.5,
        macd_histogram: 0.5,
        availability: {
          sma: "available",
          ema: "available",
          rsi: "available",
          macd: "available",
          macd_signal: "available",
          macd_histogram: "available",
        },
      },
    ],
    total_rows: 1,
    page: 1,
    page_size: 50,
    sort_by: "date",
    sort_direction: "desc",
  };
}
