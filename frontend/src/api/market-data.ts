export type Instrument = {
  symbol: string;
  name: string | null;
  asset_type: "stock" | "etf" | "index" | "crypto";
  exchange: string | null;
  currency: string | null;
  provider_symbol: string;
};

export type PriceBasis = "adjusted" | "unadjusted";

export type Candle = {
  symbol: string;
  interval: string;
  price_basis: PriceBasis;
  session_date: string | null;
  timestamp_utc: string | null;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number | null;
  source: string;
};

export type ImportRequest = {
  symbol: string;
  provider_symbol?: string;
  asset_type: Instrument["asset_type"];
  start: string;
  end: string;
  interval: "1d";
};

export type ImportResponse = {
  symbol: string;
  interval: Candle["interval"];
  requested_start: string;
  requested_end: string;
  candles_received: number;
  candles_inserted: number;
  candles_updated: number;
  candles_unchanged: number;
  source: string;
  price_basis: PriceBasis;
  imported_at: string;
  import_id: number;
};

async function requestJson(path: string, init?: RequestInit): Promise<unknown> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") throw error;
    throw new Error("Could not reach the market data API.", { cause: error });
  }

  if (!response.ok) {
    let detail = `Market data API returned HTTP ${response.status}.`;
    try {
      const body: unknown = await response.json();
      if (
        typeof body === "object" &&
        body !== null &&
        "detail" in body &&
        typeof body.detail === "string"
      ) {
        detail = body.detail;
      }
    } catch {
      // Keep the HTTP status message when the error body is not JSON.
    }
    throw new Error(detail);
  }

  try {
    return await response.json();
  } catch {
    throw new Error("Market data API returned an invalid response.");
  }
}

const assetTypes = ["stock", "etf", "index", "crypto"] as const;
const candleIntervals = ["1d", "1m", "5m", "15m", "30m", "1h"] as const;
const priceBases = ["adjusted", "unadjusted"] as const;

type JsonRecord = Record<string, unknown>;

function isRecord(value: unknown): value is JsonRecord {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isNonEmptyString(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}

function isNullableString(value: unknown): value is string | null {
  return value === null || typeof value === "string";
}

function isAssetType(value: unknown): value is Instrument["asset_type"] {
  return typeof value === "string" && assetTypes.some((type) => type === value);
}

function isCandleInterval(value: unknown): value is Candle["interval"] {
  return (
    typeof value === "string" &&
    candleIntervals.some((interval) => interval === value)
  );
}

function isPriceBasis(value: unknown): value is PriceBasis {
  return (
    typeof value === "string" && priceBases.some((basis) => basis === value)
  );
}

function isDateString(value: unknown): value is string {
  if (typeof value !== "string") return false;
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) return false;

  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (year < 1 || month < 1 || month > 12) return false;

  const leapYear = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const daysPerMonth = [
    31,
    leapYear ? 29 : 28,
    31,
    30,
    31,
    30,
    31,
    31,
    30,
    31,
    30,
    31,
  ];
  return day >= 1 && day <= daysPerMonth[month - 1];
}

function isDateTimeString(value: unknown): value is string {
  return (
    typeof value === "string" &&
    /(?:Z|[+-]\d{2}:\d{2})$/.test(value) &&
    !Number.isNaN(Date.parse(value))
  );
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function isNonNegativeInteger(value: unknown): value is number {
  return isFiniteNumber(value) && Number.isInteger(value) && value >= 0;
}

function isInstrument(value: unknown): value is Instrument {
  return (
    isRecord(value) &&
    isNonEmptyString(value.symbol) &&
    isNullableString(value.name) &&
    isAssetType(value.asset_type) &&
    isNullableString(value.exchange) &&
    isNullableString(value.currency) &&
    isNonEmptyString(value.provider_symbol)
  );
}

function isCandle(value: unknown): value is Candle {
  if (
    !isRecord(value) ||
    !isNonEmptyString(value.symbol) ||
    !isCandleInterval(value.interval) ||
    !isPriceBasis(value.price_basis) ||
    !isFiniteNumber(value.open) ||
    !isFiniteNumber(value.high) ||
    !isFiniteNumber(value.low) ||
    !isFiniteNumber(value.close) ||
    !(value.volume === null || isFiniteNumber(value.volume)) ||
    !isNonEmptyString(value.source)
  ) {
    return false;
  }

  if (value.interval === "1d") {
    if (!isDateString(value.session_date) || value.timestamp_utc !== null) {
      return false;
    }
  } else if (
    value.session_date !== null ||
    !isDateTimeString(value.timestamp_utc)
  ) {
    return false;
  }

  return (
    value.open > 0 &&
    value.high > 0 &&
    value.low > 0 &&
    value.close > 0 &&
    value.high >= Math.max(value.open, value.close, value.low) &&
    value.low <= Math.min(value.open, value.close, value.high) &&
    (value.volume === null || value.volume >= 0)
  );
}

function isImportResponse(value: unknown): value is ImportResponse {
  return (
    isRecord(value) &&
    isNonEmptyString(value.symbol) &&
    value.interval === "1d" &&
    isDateString(value.requested_start) &&
    isDateString(value.requested_end) &&
    value.requested_start <= value.requested_end &&
    isNonNegativeInteger(value.candles_received) &&
    isNonNegativeInteger(value.candles_inserted) &&
    isNonNegativeInteger(value.candles_updated) &&
    isNonNegativeInteger(value.candles_unchanged) &&
    isNonEmptyString(value.source) &&
    isPriceBasis(value.price_basis) &&
    isDateTimeString(value.imported_at) &&
    isNonNegativeInteger(value.import_id)
  );
}

export async function fetchInstruments(
  signal?: AbortSignal,
): Promise<Instrument[]> {
  const data = await requestJson("/api/data/instruments", { signal });
  if (!Array.isArray(data) || !data.every(isInstrument)) {
    throw new Error(
      "Market data API returned an unexpected instruments response.",
    );
  }
  return data;
}

export async function fetchCandles(
  symbol: string,
  priceBasis: PriceBasis = "adjusted",
  signal?: AbortSignal,
): Promise<Candle[]> {
  const params = new URLSearchParams({
    symbol,
    interval: "1d",
    price_basis: priceBasis,
  });
  const data = await requestJson(`/api/data/candles?${params}`, { signal });
  if (
    !Array.isArray(data) ||
    !data.every(isCandle) ||
    !data.every((candle) => candle.price_basis === priceBasis)
  ) {
    throw new Error("Market data API returned an unexpected candles response.");
  }
  return data;
}

export async function importHistory(
  request: ImportRequest,
  signal?: AbortSignal,
): Promise<ImportResponse> {
  const data = await requestJson("/api/data/import", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
    signal,
  });
  if (!isImportResponse(data)) {
    throw new Error("Market data API returned an unexpected import response.");
  }
  return data;
}
