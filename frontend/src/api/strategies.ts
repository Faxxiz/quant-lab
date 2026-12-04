export type StrategyValue =
  "close" | "sma" | "ema" | "rsi" | "macd" | "macd_signal" | "macd_histogram";
export type StrategyOperator =
  | "greater_than"
  | "less_than"
  | "greater_than_or_equal"
  | "less_than_or_equal"
  | "crosses_above"
  | "crosses_below";
export type RuleCondition = {
  value: StrategyValue;
  operator: StrategyOperator;
  threshold: number;
  parameters: Record<string, number>;
};
export type RuleGroup = { logic: "all" | "any"; conditions: RuleCondition[] };
export type StrategyDefinition = {
  definition_schema_version: number;
  interval: "1d" | "1m" | "5m" | "15m" | "30m" | "1h";
  price_basis: "adjusted" | "unadjusted";
  direction: "long" | "short" | "both";
  entry: RuleGroup;
  exit: RuleGroup;
};
export type Strategy = {
  strategy_id: number;
  name: string;
  description: string | null;
  status: "active" | "archived";
  created_at: string;
  updated_at: string;
  current_revision: number;
  definition: StrategyDefinition;
};
export type StrategyPayload = Pick<Strategy, "name" | "description"> & {
  definition: StrategyDefinition;
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch (error) {
    throw new Error(
      error instanceof Error
        ? error.message
        : "Could not reach the strategy API.",
      { cause: error },
    );
  }
  if (!response.ok) {
    let detail = `Strategy API returned HTTP ${response.status}.`;
    try {
      const body: unknown = await response.json();
      if (typeof body === "object" && body !== null && "detail" in body) {
        const value = body.detail;
        detail = typeof value === "string" ? value : JSON.stringify(value);
      }
    } catch {
      /* use status message */
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}
export const fetchStrategies = (signal?: AbortSignal) =>
  request<Strategy[]>("/api/strategies", { signal });
export const createStrategy = (payload: StrategyPayload) =>
  request<Strategy>("/api/strategies", {
    method: "POST",
    body: JSON.stringify(payload),
  });
export const updateStrategy = (
  id: number,
  revision: number,
  payload: StrategyPayload,
) =>
  request<Strategy>(`/api/strategies/${id}`, {
    method: "PUT",
    headers: { "If-Match": String(revision) },
    body: JSON.stringify(payload),
  });
export const archiveStrategy = (id: number) =>
  request<Strategy>(`/api/strategies/${id}`, { method: "DELETE" });
