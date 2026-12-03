import type { Instrument, PriceBasis } from "../api/market-data";

export function assetTypeLabel(value: Instrument["asset_type"]): string {
  switch (value) {
    case "stock":
      return "Stock";
    case "etf":
      return "ETF";
    case "index":
      return "Index";
    case "crypto":
      return "Cryptocurrency";
  }
}

export function priceBasisLabel(value: PriceBasis): string {
  return value === "adjusted" ? "Adjusted" : "Unadjusted";
}
