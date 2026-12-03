import { useEffect, useState } from "react";
import {
  fetchInstruments,
  fetchScanner,
  type Instrument,
  type PriceBasis,
  type ScannerResponse,
  type ScannerRow,
} from "../api/market-data";
import { Button } from "../components/ui/Button";
import { Notice } from "../components/ui/Notice";

const initialOptions = {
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
};

type IndicatorName = "sma" | "ema" | "rsi" | "macd";
type ValueName =
  "sma" | "ema" | "rsi" | "macd" | "macd_signal" | "macd_histogram";

const indicatorLabels: Record<IndicatorName, string> = {
  sma: "Simple moving average",
  ema: "Exponential moving average",
  rsi: "Relative strength index",
  macd: "Moving average convergence/divergence",
};

const periodLabels: Record<string, string> = {
  sma_period: "Window",
  ema_period: "Window",
  rsi_period: "Window",
  macd_fast_period: "Fast",
  macd_slow_period: "Slow",
  macd_signal_period: "Signal",
};

function display(value: number) {
  return value.toLocaleString(undefined, { maximumFractionDigits: 4 });
}

function valueTone(name: ValueName, value: number): string {
  if (name === "rsi")
    return value >= 70
      ? "value-rsi-high"
      : value <= 30
        ? "value-rsi-low"
        : "value-neutral";
  if (name === "macd" || name === "macd_signal" || name === "macd_histogram") {
    return value > 0
      ? "value-positive"
      : value < 0
        ? "value-negative"
        : "value-neutral";
  }
  return "";
}

function IndicatorCell({ row, name }: { row: ScannerRow; name: ValueName }) {
  const value = row[name];
  const availability = row.availability[name];
  if (availability === "warm_up") {
    return (
      <td>
        <span
          className="availability-tag availability-warmup"
          title="Not enough earlier candles to calculate this value"
        >
          Warm-up
        </span>
      </td>
    );
  }
  if (availability === "calculation_error" || value === null) {
    return (
      <td>
        <span
          className="availability-tag availability-error"
          title="A value was expected but the calculation did not produce one"
        >
          Calc issue
        </span>
      </td>
    );
  }
  return <td className={valueTone(name, value)}>{display(value)}</td>;
}

export function MarketScannerPage() {
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [instrumentsLoading, setInstrumentsLoading] = useState(true);
  const [symbol, setSymbol] = useState("");
  const [basis, setBasis] = useState<PriceBasis>("adjusted");
  const [options, setOptions] = useState(initialOptions);
  const [result, setResult] = useState<ScannerResponse | null>(null);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [loadedKey, setLoadedKey] = useState("");
  const requestKey = JSON.stringify([symbol, basis, options, refresh]);
  const loading = instrumentsLoading || (!!symbol && loadedKey !== requestKey);

  useEffect(() => {
    const controller = new AbortController();
    fetchInstruments(controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return;
        setInstruments(items);
        setSymbol((current) => current || items[0]?.symbol || "");
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted)
          setError(
            reason instanceof Error
              ? reason.message
              : "Could not load stored instruments.",
          );
      })
      .finally(() => {
        if (!controller.signal.aborted) setInstrumentsLoading(false);
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!symbol) return;
    const controller = new AbortController();
    fetchScanner(symbol, basis, options, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) {
          setResult(data);
          setError("");
        }
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted)
          setError(
            reason instanceof Error
              ? reason.message
              : "Could not calculate indicators.",
          );
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadedKey(requestKey);
      });
    return () => controller.abort();
  }, [symbol, basis, options, refresh, requestKey]);

  const setPeriod = (key: keyof typeof initialOptions, value: string) => {
    const parsed = Number(value);
    if (Number.isInteger(parsed) && parsed >= 1 && parsed <= 500)
      setOptions((current) => ({ ...current, [key]: parsed }));
  };

  const activeIndicators: IndicatorName[] = (
    ["sma", "ema", "rsi", "macd"] as const
  ).filter((name) => options[`include_${name}`]);
  const rowsWithCalculationIssues =
    result?.rows.filter((row) =>
      activeIndicators.some((name) => {
        const keys: ValueName[] =
          name === "macd" ? ["macd", "macd_signal", "macd_histogram"] : [name];
        return keys.some(
          (key) => row.availability[key] === "calculation_error",
        );
      }),
    ).length ?? 0;

  return (
    <section className="scanner-page" aria-labelledby="scanner-title">
      <header className="scanner-heading">
        <div>
          <p className="eyebrow">LOCAL RESEARCH · DAILY</p>
          <h1 id="scanner-title">Market Scanner</h1>
          <p className="page-description">
            Explore technical indicators calculated from stored closing prices.
          </p>
        </div>
        <Button
          onClick={() => setRefresh((value) => value + 1)}
          disabled={!symbol || loading}
        >
          Refresh data
        </Button>
      </header>

      <section className="scanner-workspace" aria-label="Scanner settings">
        <div className="scanner-selection">
          <label className="scanner-field scanner-instrument-field">
            <span>Instrument</span>
            <select
              value={symbol}
              onChange={(event) => setSymbol(event.target.value)}
            >
              {instruments.length === 0 ? (
                <option value="">No stored instruments</option>
              ) : (
                instruments.map((item) => (
                  <option key={item.symbol} value={item.symbol}>
                    {item.symbol}
                    {item.name ? ` · ${item.name}` : ""}
                  </option>
                ))
              )}
            </select>
          </label>
          <label className="scanner-field scanner-basis-field">
            <span>Price basis</span>
            <select
              value={basis}
              onChange={(event) => setBasis(event.target.value as PriceBasis)}
            >
              <option value="adjusted">Adjusted</option>
              <option value="unadjusted">Unadjusted</option>
            </select>
          </label>
          <div className="scanner-selection-meta">
            <span>Interval</span>
            <strong>Daily</strong>
          </div>
        </div>

        <div className="scanner-config-header">
          <div>
            <h2>Indicators</h2>
            <p>Select calculations and set their lookback periods.</p>
          </div>
          <span className="scanner-config-defaults">
            Defaults: SMA 20 · EMA 20 · RSI 14 · MACD 12 / 26 / 9
          </span>
        </div>
        <div className="scanner-indicators">
          {(["sma", "ema", "rsi", "macd"] as const).map((name) => {
            const enabledKey = `include_${name}` as const;
            const periodKeys =
              name === "macd"
                ? ([
                    "macd_fast_period",
                    "macd_slow_period",
                    "macd_signal_period",
                  ] as const)
                : [`${name}_period` as const];
            return (
              <fieldset
                className={`scanner-indicator ${options[enabledKey] ? "is-enabled" : ""}`}
                key={name}
              >
                <legend>
                  <label>
                    <input
                      type="checkbox"
                      checked={options[enabledKey]}
                      onChange={(event) =>
                        setOptions((current) => ({
                          ...current,
                          [enabledKey]: event.target.checked,
                        }))
                      }
                    />
                    <span>{name.toUpperCase()}</span>
                  </label>
                </legend>
                <p>{indicatorLabels[name]}</p>
                <div className="scanner-periods">
                  {periodKeys.map((key) => (
                    <label className="period-field" key={key}>
                      <span>{periodLabels[key]}</span>
                      <input
                        aria-label={`${name.toUpperCase()} ${periodLabels[key]} period`}
                        type="number"
                        min="1"
                        max="500"
                        value={options[key]}
                        disabled={!options[enabledKey]}
                        onChange={(event) => setPeriod(key, event.target.value)}
                      />
                    </label>
                  ))}
                </div>
              </fieldset>
            );
          })}
        </div>
      </section>

      {!loading && error && <Notice tone="error">{error}</Notice>}
      {loading && (
        <Notice tone="info">
          Loading locally stored candles and calculating indicators…
        </Notice>
      )}
      {!instrumentsLoading && !loading && !error && !symbol && (
        <Notice tone="info">
          No instruments are stored yet. Import daily history from Market Data
          first.
        </Notice>
      )}
      {!loading && !error && symbol && result?.rows.length === 0 && (
        <Notice tone="info">
          No {basis} daily candles are stored for {symbol}.
        </Notice>
      )}

      {!loading && !error && result && result.rows.length > 0 && (
        <section className="scanner-results" aria-label="Indicator results">
          <div className="scanner-results-header">
            <div>
              <h2>
                {result.instrument.symbol}
                <span>
                  {result.instrument.name || result.instrument.asset_type}
                </span>
              </h2>
              <p>
                {result.rows.length.toLocaleString()} stored candles ·{" "}
                {result.price_basis} prices
              </p>
            </div>
            <div
              className="availability-legend"
              aria-label="Value availability legend"
            >
              <span>
                <i className="legend-dot legend-warmup" />
                Warm-up
              </span>
              {rowsWithCalculationIssues > 0 && (
                <span>
                  <i className="legend-dot legend-error" />
                  Calculation issue
                </span>
              )}
              <span>
                <i className="legend-dot legend-value" />
                Calculated
              </span>
            </div>
          </div>
          {rowsWithCalculationIssues > 0 && (
            <Notice tone="error">
              {rowsWithCalculationIssues} row(s) had an indicator value missing
              after its warm-up period. Check the stored dataset and calculation
              output.
            </Notice>
          )}
          <div className="table-scroll scanner-table-scroll" tabIndex={0}>
            <table className="scanner-table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Close</th>
                  {options.include_sma && (
                    <th>
                      SMA <small>{options.sma_period}</small>
                    </th>
                  )}
                  {options.include_ema && (
                    <th>
                      EMA <small>{options.ema_period}</small>
                    </th>
                  )}
                  {options.include_rsi && (
                    <th>
                      RSI <small>{options.rsi_period}</small>
                    </th>
                  )}
                  {options.include_macd && (
                    <>
                      <th>MACD</th>
                      <th>Signal</th>
                      <th>Histogram</th>
                    </>
                  )}
                </tr>
              </thead>
              <tbody>
                {result.rows.map((row) => (
                  <tr key={row.date}>
                    <td>{row.date}</td>
                    <td>{display(row.close)}</td>
                    {options.include_sma && (
                      <IndicatorCell row={row} name="sma" />
                    )}
                    {options.include_ema && (
                      <IndicatorCell row={row} name="ema" />
                    )}
                    {options.include_rsi && (
                      <IndicatorCell row={row} name="rsi" />
                    )}
                    {options.include_macd && (
                      <>
                        <IndicatorCell row={row} name="macd" />
                        <IndicatorCell row={row} name="macd_signal" />
                        <IndicatorCell row={row} name="macd_histogram" />
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="scanner-source-note">
            Values use candles present in local storage. No missing sessions are
            inferred or filled; absent dates cannot be classified without an
            exchange calendar.
          </p>
        </section>
      )}
    </section>
  );
}
