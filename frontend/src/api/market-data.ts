export type Instrument = {
  instrument_id: number;
  symbol: string;
  name: string | null;
  asset_type: "stock" | "etf" | "index" | "crypto";
  exchange: string | null;
  currency: string | null;
  provider_symbol: string;
  provider_identifiers: {
    provider_name: string;
    provider_symbol: string;
    exchange_identifier: string | null;
  }[];
};

export type PriceBasis = "adjusted" | "unadjusted";

export type ScannerParameters = {
  sma_period: number | null;
  ema_period: number | null;
  rsi_period: number | null;
  macd_fast_period: number | null;
  macd_slow_period: number | null;
  macd_signal_period: number | null;
};

export type ScannerRow = {
  date: string;
  close: number;
  sma: number | null;
  ema: number | null;
  rsi: number | null;
  macd: number | null;
  macd_signal: number | null;
  macd_histogram: number | null;
  availability: Record<
    "sma" | "ema" | "rsi" | "macd" | "macd_signal" | "macd_histogram",
    "available" | "warm_up" | "calculation_error" | null
  >;
};

export type ScannerResponse = {
  instrument_id: number;
  instrument: Instrument;
  interval: "1d";
  price_basis: PriceBasis;
  parameters: ScannerParameters;
  conventions: {
    ema: string;
    rsi: string;
    macd: string;
    missing_values: string;
  };
  rows: ScannerRow[];
  total_rows: number;
  page: number;
  page_size: number;
  sort_by: ScannerSortBy;
  sort_direction: "asc" | "desc";
};

export type ScannerSortBy =
  | "date"
  | "close"
  | "sma"
  | "ema"
  | "rsi"
  | "macd"
  | "macd_signal"
  | "macd_histogram";

export type ScannerQuery = {
  start: string;
  end: string;
  sort_by: ScannerSortBy;
  sort_direction: "asc" | "desc";
  page: number;
  page_size: number;
};

export type Candle = {
  instrument_id: number;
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
  created_import_id: number | null;
  last_updated_import_id: number | null;
};

export type ImportRequest = {
  instrument_id?: number;
  symbol: string;
  provider_symbol?: string;
  exchange?: string;
  currency?: string;
  asset_type: Instrument["asset_type"];
  start: string;
  end: string;
  interval: "1d";
};

export type ImportResponse = {
  instrument_id: number;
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
  provider_symbol: string | null;
  provider_parameters: Record<string, unknown> | null;
};

export type DatasetCoverage = {
  instrument_id: number;
  symbol: string;
  name: string | null;
  asset_type: Instrument["asset_type"];
  exchange: string | null;
  currency: string | null;
  provider_symbol: string;
  interval: Candle["interval"];
  price_basis: PriceBasis;
  first_date: string;
  last_date: string;
  candle_count: number;
  latest_imported_at: string | null;
  provider: string | null;
  issues: { code: string; count: number }[];
};

export type CoverageResponse = {
  instrument_count: number;
  candle_count: number;
  datasets: DatasetCoverage[];
  instruments_without_data: Instrument[];
  checks: { code: string; status: string }[];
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

function isScannerRow(value: unknown): value is ScannerRow {
  if (
    !isRecord(value) ||
    !isDateString(value.date) ||
    !isFiniteNumber(value.close) ||
    !isRecord(value.availability)
  ) {
    return false;
  }
  const availability = value.availability;
  const keys = [
    "sma",
    "ema",
    "rsi",
    "macd",
    "macd_signal",
    "macd_histogram",
  ] as const;
  return keys.every((key) => {
    const indicatorValue = value[key];
    const status = availability[key];
    return (
      (indicatorValue === null || isFiniteNumber(indicatorValue)) &&
      (status === null ||
        status === "available" ||
        status === "warm_up" ||
        status === "calculation_error")
    );
  });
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

function isPositiveInteger(value: unknown): value is number {
  return isNonNegativeInteger(value) && value > 0;
}

function isInstrument(value: unknown): value is Instrument {
  return (
    isRecord(value) &&
    isPositiveInteger(value.instrument_id) &&
    isNonEmptyString(value.symbol) &&
    isNullableString(value.name) &&
    isAssetType(value.asset_type) &&
    isNullableString(value.exchange) &&
    isNullableString(value.currency) &&
    isNonEmptyString(value.provider_symbol) &&
    Array.isArray(value.provider_identifiers) &&
    value.provider_identifiers.every(
      (identifier) =>
        isRecord(identifier) &&
        isNonEmptyString(identifier.provider_name) &&
        isNonEmptyString(identifier.provider_symbol) &&
        isNullableString(identifier.exchange_identifier),
    )
  );
}

function isCandle(value: unknown): value is Candle {
  if (
    !isRecord(value) ||
    !isPositiveInteger(value.instrument_id) ||
    !isNonEmptyString(value.symbol) ||
    !isCandleInterval(value.interval) ||
    !isPriceBasis(value.price_basis) ||
    !isFiniteNumber(value.open) ||
    !isFiniteNumber(value.high) ||
    !isFiniteNumber(value.low) ||
    !isFiniteNumber(value.close) ||
    !(value.volume === null || isFiniteNumber(value.volume)) ||
    !isNonEmptyString(value.source) ||
    !(
      value.created_import_id === null ||
      isPositiveInteger(value.created_import_id)
    ) ||
    !(
      value.last_updated_import_id === null ||
      isPositiveInteger(value.last_updated_import_id)
    )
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
    isPositiveInteger(value.instrument_id) &&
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
    isPositiveInteger(value.import_id) &&
    isNullableString(value.provider_symbol) &&
    (value.provider_parameters === null || isRecord(value.provider_parameters))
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

export async function fetchCoverage(
  signal?: AbortSignal,
): Promise<CoverageResponse> {
  const data = await requestJson("/api/data/coverage", { signal });
  if (
    !isRecord(data) ||
    !isNonNegativeInteger(data.instrument_count) ||
    !isNonNegativeInteger(data.candle_count) ||
    !Array.isArray(data.datasets) ||
    !Array.isArray(data.instruments_without_data) ||
    !data.instruments_without_data.every(isInstrument) ||
    !Array.isArray(data.checks)
  ) {
    throw new Error(
      "Market data API returned an unexpected coverage response.",
    );
  }
  const datasets = data.datasets as unknown[];
  if (
    !datasets.every(
      (item) =>
        isRecord(item) &&
        isPositiveInteger(item.instrument_id) &&
        isNonEmptyString(item.symbol) &&
        isNullableString(item.name) &&
        isAssetType(item.asset_type) &&
        isNullableString(item.exchange) &&
        isNullableString(item.currency) &&
        isNonEmptyString(item.provider_symbol) &&
        isCandleInterval(item.interval) &&
        isPriceBasis(item.price_basis) &&
        typeof item.first_date === "string" &&
        typeof item.last_date === "string" &&
        (item.interval === "1d"
          ? (!item.first_date || isDateString(item.first_date)) &&
            (!item.last_date || isDateString(item.last_date))
          : (!item.first_date || isDateTimeString(item.first_date)) &&
            (!item.last_date || isDateTimeString(item.last_date))) &&
        (item.first_date === "") === (item.last_date === "") &&
        (!item.first_date || item.first_date <= item.last_date) &&
        isNonNegativeInteger(item.candle_count) &&
        item.candle_count > 0 &&
        (item.latest_imported_at === null ||
          isDateTimeString(item.latest_imported_at)) &&
        (item.provider === null || isNonEmptyString(item.provider)) &&
        Array.isArray(item.issues) &&
        item.issues.every(
          (issue) =>
            isRecord(issue) &&
            isNonEmptyString(issue.code) &&
            isNonNegativeInteger(issue.count) &&
            issue.count > 0,
        ),
    ) ||
    !data.checks.every(
      (check) =>
        isRecord(check) &&
        isNonEmptyString(check.code) &&
        isNonEmptyString(check.status),
    ) ||
    new Set((data.checks as { code: string }[]).map((check) => check.code))
      .size !== data.checks.length
  ) {
    throw new Error("Market data API returned an unexpected coverage dataset.");
  }
  const typedDatasets = datasets as DatasetCoverage[];
  const datasetInstrumentIds = new Set(
    typedDatasets.map((item) => item.instrument_id),
  );
  const datasetIdentities = typedDatasets.map(
    (item) => `${item.instrument_id}\0${item.interval}\0${item.price_basis}`,
  );
  const emptyInstrumentIds = data.instruments_without_data.map(
    (item) => (item as Instrument).instrument_id,
  );
  if (
    data.candle_count !==
      typedDatasets.reduce((total, item) => total + item.candle_count, 0) ||
    data.instrument_count !== datasetInstrumentIds.size ||
    new Set(datasetIdentities).size !== datasetIdentities.length ||
    new Set(emptyInstrumentIds).size !== emptyInstrumentIds.length ||
    emptyInstrumentIds.some((id) => datasetInstrumentIds.has(id)) ||
    data.instrument_count + emptyInstrumentIds.length !==
      new Set([...datasetInstrumentIds, ...emptyInstrumentIds]).size
  ) {
    throw new Error("Market data API returned inconsistent coverage totals.");
  }
  return data as unknown as CoverageResponse;
}

export async function fetchCandles(
  identity: string | number,
  priceBasis: PriceBasis = "adjusted",
  signal?: AbortSignal,
): Promise<Candle[]> {
  const params = new URLSearchParams({
    interval: "1d",
    price_basis: priceBasis,
  });
  params.set(
    typeof identity === "number" ? "instrument_id" : "symbol",
    String(identity),
  );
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

export async function fetchScanner(
  identity: string | number,
  priceBasis: PriceBasis,
  options: {
    include_sma: boolean;
    include_ema: boolean;
    include_rsi: boolean;
    include_macd: boolean;
    sma_period: number;
    ema_period: number;
    rsi_period: number;
    macd_fast_period: number;
    macd_slow_period: number;
    macd_signal_period: number;
  },
  query: ScannerQuery,
  signal?: AbortSignal,
): Promise<ScannerResponse> {
  const params = new URLSearchParams({
    interval: "1d",
    price_basis: priceBasis,
  });
  params.set(
    typeof identity === "number" ? "instrument_id" : "symbol",
    String(identity),
  );
  for (const [key, value] of Object.entries(options))
    params.set(key, String(value));
  for (const [key, value] of Object.entries(query))
    if (value !== "") params.set(key, String(value));
  const value = await requestJson(`/api/data/scanner?${params}`, { signal });
  if (
    !isRecord(value) ||
    !isPositiveInteger(value.instrument_id) ||
    !isInstrument(value.instrument) ||
    value.interval !== "1d" ||
    value.price_basis !== priceBasis ||
    !isRecord(value.parameters) ||
    !isRecord(value.conventions) ||
    !Array.isArray(value.rows) ||
    !value.rows.every(isScannerRow) ||
    !Number.isInteger(value.total_rows) ||
    !Number.isInteger(value.page) ||
    !Number.isInteger(value.page_size) ||
    typeof value.sort_by !== "string" ||
    ![
      "date",
      "close",
      "sma",
      "ema",
      "rsi",
      "macd",
      "macd_signal",
      "macd_histogram",
    ].includes(value.sort_by) ||
    (value.sort_direction !== "asc" && value.sort_direction !== "desc")
  ) {
    throw new Error("Market data API returned an unexpected scanner response.");
  }
  return value as unknown as ScannerResponse;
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
