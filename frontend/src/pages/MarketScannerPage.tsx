import { useState } from "react";
import {
  useInstrumentsQuery,
  useScannerQuery,
  type ScannerSelection,
} from "../api/queries";
import type { PriceBasis, ScannerRow, ScannerSortBy } from "../api/market-data";
import { Button } from "../components/ui/ActionButton";
import { Notice } from "../components/ui/Notice";
import { DatePickerField } from "../components/forms/DatePickerField";
import { InstrumentCombobox } from "../components/forms/InstrumentCombobox";
import {
  SelectField,
  type SelectOption,
} from "../components/forms/SelectField";
import { NumberField } from "../components/ui/number-field";
import { assetTypeLabel, priceBasisLabel } from "../lib/market-data-labels";
import { Checkbox } from "../components/ui/checkbox";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "../components/ui/tooltip";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../components/ui/table";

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

function describeSelection(selection: ScannerSelection) {
  const { options, query } = selection;
  const enabled =
    (["sma", "ema", "rsi", "macd"] as const)
      .filter((name) => options[`include_${name}`])
      .map((name) => {
        if (name === "macd")
          return `MACD ${options.macd_fast_period}/${options.macd_slow_period}/${options.macd_signal_period}`;
        return `${name.toUpperCase()} ${options[`${name}_period`]}`;
      })
      .join(", ") || "no indicators";
  return `${selection.symbol} · ${priceBasisLabel(selection.basis)} · ${query.start || "all dates"} to ${query.end || "latest"} · ${enabled} · ${query.sort_by} ${query.sort_direction} · page ${query.page} (${query.page_size} rows)`;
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
      <TableCell>
        <Tooltip>
          <TooltipTrigger
            render={
              <span
                tabIndex={0}
                className="availability-tag availability-warmup"
              />
            }
          >
            Warm-up
          </TooltipTrigger>
          <TooltipContent>
            Not enough earlier candles to calculate this value.
          </TooltipContent>
        </Tooltip>
      </TableCell>
    );
  }
  if (availability === "calculation_error" || value === null) {
    return (
      <TableCell>
        <Tooltip>
          <TooltipTrigger
            render={
              <span
                tabIndex={0}
                className="availability-tag availability-error"
              />
            }
          >
            Calc issue
          </TooltipTrigger>
          <TooltipContent>
            A value was expected but the calculation did not produce one.
          </TooltipContent>
        </Tooltip>
      </TableCell>
    );
  }
  return (
    <TableCell className={valueTone(name, value)}>{display(value)}</TableCell>
  );
}

export function MarketScannerPage() {
  const instrumentsQuery = useInstrumentsQuery();
  const instruments = instrumentsQuery.data || [];
  const [selectedInstrumentId, setSelectedInstrumentId] = useState<
    number | null
  >(null);
  const [basis, setBasis] = useState<PriceBasis>("adjusted");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [sortBy, setSortBy] = useState<ScannerSortBy>("date");
  const [sortDirection, setSortDirection] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [options, setOptions] = useState(initialOptions);
  const [refresh, setRefresh] = useState(0);
  const activeInstrument =
    instruments.find((item) => item.instrument_id === selectedInstrumentId) ??
    instruments[0];
  const activeSymbol = activeInstrument?.symbol ?? "";
  const activeInstrumentId = activeInstrument?.instrument_id ?? 0;

  const scannerSelection: ScannerSelection = {
    instrumentId: activeInstrumentId,
    symbol: activeSymbol,
    basis,
    options,
    query: {
      start,
      end,
      sort_by: sortBy,
      sort_direction: sortDirection,
      page,
      page_size: pageSize,
    },
    refresh,
  };
  const scannerQuery = useScannerQuery(
    scannerSelection,
    !instrumentsQuery.isPending && Boolean(activeInstrument),
  );
  const result = scannerQuery.data?.response;
  const displayedOptions = scannerQuery.data?.selection.options ?? options;
  const loading = instrumentsQuery.isPending || scannerQuery.isFetching;
  const error = instrumentsQuery.error ?? scannerQuery.error;
  const errorMessage =
    error instanceof Error ? error.message : "Could not load scanner data.";

  const updateOptions = (
    update: (current: typeof options) => typeof options,
  ) => {
    setPage(1);
    setOptions(update);
  };

  const setPeriod = (key: keyof typeof initialOptions, value: number) => {
    if (Number.isInteger(value) && value >= 1 && value <= 500)
      updateOptions((current) => ({ ...current, [key]: value }));
  };

  const sortOptions: SelectOption[] = [
    { value: "date", label: "Date" },
    { value: "close", label: "Close" },
    ...(options.include_sma ? [{ value: "sma", label: "SMA" }] : []),
    ...(options.include_ema ? [{ value: "ema", label: "EMA" }] : []),
    ...(options.include_rsi ? [{ value: "rsi", label: "RSI" }] : []),
    ...(options.include_macd
      ? [
          { value: "macd", label: "MACD" },
          { value: "macd_signal", label: "Signal" },
          { value: "macd_histogram", label: "Histogram" },
        ]
      : []),
  ];
  const rowsWithCalculationIssues =
    result?.rows.filter((row) =>
      (Object.keys(indicatorLabels) as IndicatorName[]).some(
        (name) =>
          displayedOptions[`include_${name}`] &&
          (() => {
            const keys: ValueName[] =
              name === "macd"
                ? ["macd", "macd_signal", "macd_histogram"]
                : [name];
            return keys.some(
              (key) => row.availability[key] === "calculation_error",
            );
          })(),
      ),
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
          disabled={!activeSymbol || scannerQuery.isFetching}
        >
          Refresh data
        </Button>
      </header>

      <section className="scanner-workspace" aria-label="Scanner settings">
        <div className="scanner-selection">
          <InstrumentCombobox
            label="Instrument"
            value={activeInstrument?.instrument_id ?? null}
            instruments={instruments}
            onValueChange={(value) => {
              setPage(1);
              setSelectedInstrumentId(value);
            }}
            className="scanner-instrument-field"
          />
          <SelectField
            label="Price basis"
            value={basis}
            onValueChange={(value) => {
              setPage(1);
              setBasis(value as PriceBasis);
            }}
            options={[
              { value: "adjusted", label: "Adjusted" },
              { value: "unadjusted", label: "Unadjusted" },
            ]}
            className="scanner-basis-field"
          />
          <div className="scanner-selection-meta">
            <span>Interval</span>
            <strong>Daily</strong>
          </div>
        </div>

        <div className="scanner-filters" aria-label="Filter and sort results">
          <DatePickerField
            label="From"
            value={start}
            onChange={(value) => {
              setPage(1);
              setStart(value);
            }}
          />
          <DatePickerField
            label="To"
            value={end}
            onChange={(value) => {
              setPage(1);
              setEnd(value);
            }}
          />
          <SelectField
            label="Sort by"
            value={sortBy}
            options={sortOptions}
            onValueChange={(value) => {
              setPage(1);
              setSortBy(value as ScannerSortBy);
            }}
          />
          <SelectField
            label="Direction"
            value={sortDirection}
            options={[
              { value: "desc", label: "Descending" },
              { value: "asc", label: "Ascending" },
            ]}
            onValueChange={(value) => {
              setPage(1);
              setSortDirection(value as "asc" | "desc");
            }}
          />
          <SelectField
            label="Rows"
            value={String(pageSize)}
            options={[25, 50, 100, 250].map((size) => ({
              value: String(size),
              label: String(size),
            }))}
            onValueChange={(value) => {
              setPage(1);
              setPageSize(Number(value));
            }}
          />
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
                    <Checkbox
                      checked={options[enabledKey]}
                      aria-label={`Enable ${name.toUpperCase()}`}
                      onCheckedChange={(checked) => {
                        if (
                          checked !== true &&
                          ((name === "sma" && sortBy === "sma") ||
                            (name === "ema" && sortBy === "ema") ||
                            (name === "rsi" && sortBy === "rsi") ||
                            (name === "macd" &&
                              [
                                "macd",
                                "macd_signal",
                                "macd_histogram",
                              ].includes(sortBy)))
                        )
                          setSortBy("date");
                        updateOptions((current) => ({
                          ...current,
                          [enabledKey]: checked === true,
                        }));
                      }}
                    />
                    <span>{name.toUpperCase()}</span>
                  </label>
                </legend>
                <p>{indicatorLabels[name]}</p>
                <div className="scanner-periods">
                  {periodKeys.map((key) => (
                    <label className="period-field" key={key}>
                      <span>{periodLabels[key]}</span>
                      <NumberField
                        label={`${name.toUpperCase()} ${periodLabels[key]} period`}
                        value={options[key]}
                        min={1}
                        max={500}
                        disabled={!options[enabledKey]}
                        onValueChange={(value) => setPeriod(key, value)}
                      />
                    </label>
                  ))}
                </div>
              </fieldset>
            );
          })}
        </div>
      </section>

      {instrumentsQuery.isError && <Notice tone="error">{errorMessage}</Notice>}
      {(loading || scannerQuery.isPlaceholderData) && (
        <Notice tone={scannerQuery.isError ? "error" : "info"}>
          {result && scannerQuery.isPlaceholderData
            ? `${scannerQuery.isError ? "Could not load" : "Loading"} ${describeSelection(scannerSelection)}. Showing previous results for ${describeSelection(scannerQuery.data.selection)}.`
            : "Loading locally stored candles and calculating indicators…"}
        </Notice>
      )}
      {scannerQuery.isError && <Notice tone="error">{errorMessage}</Notice>}
      {!instrumentsQuery.isPending && !loading && !error && !activeSymbol && (
        <Notice tone="info">
          No instruments are stored yet. Import daily history from Market Data
          first.
        </Notice>
      )}
      {!scannerQuery.isPlaceholderData &&
        !loading &&
        !error &&
        activeSymbol &&
        result?.rows.length === 0 && (
          <Notice tone="info">
            No {priceBasisLabel(basis).toLowerCase()} daily candles match the
            current filters for {activeSymbol}.
          </Notice>
        )}

      {result && result.rows.length > 0 && (
        <section className="scanner-results" aria-label="Indicator results">
          <div className="scanner-results-header">
            <div>
              <h2>
                {result.instrument.symbol}
                <span>
                  {result.instrument.name ||
                    assetTypeLabel(result.instrument.asset_type)}
                </span>
              </h2>
              <p>
                {result.total_rows.toLocaleString()} matching candles ·{" "}
                {priceBasisLabel(result.price_basis)} prices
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
          <div className="scanner-pagination" aria-label="Result pages">
            <span>
              Page {result.page} of{" "}
              {Math.max(1, Math.ceil(result.total_rows / result.page_size))}
            </span>
            <Button
              onClick={() => setPage((current) => Math.max(1, current - 1))}
              disabled={page <= 1 || loading}
            >
              Previous
            </Button>
            <Button
              onClick={() =>
                setPage((current) =>
                  Math.min(
                    Math.ceil(result.total_rows / result.page_size),
                    current + 1,
                  ),
                )
              }
              disabled={
                page >= Math.ceil(result.total_rows / result.page_size) ||
                loading
              }
            >
              Next
            </Button>
          </div>
          {rowsWithCalculationIssues > 0 && (
            <Notice tone="error">
              {rowsWithCalculationIssues} row(s) had an indicator value missing
              after its warm-up period. Check the stored dataset and calculation
              output.
            </Notice>
          )}
          <div className="table-scroll scanner-table-scroll" tabIndex={0}>
            <Table
              className="scanner-table"
              containerClassName="overflow-visible"
            >
              <TableHeader>
                <TableRow>
                  <TableHead>Date</TableHead>
                  <TableHead>Close</TableHead>
                  {displayedOptions.include_sma && (
                    <TableHead>
                      SMA <small>{displayedOptions.sma_period}</small>
                    </TableHead>
                  )}
                  {displayedOptions.include_ema && (
                    <TableHead>
                      EMA <small>{displayedOptions.ema_period}</small>
                    </TableHead>
                  )}
                  {displayedOptions.include_rsi && (
                    <TableHead>
                      RSI <small>{displayedOptions.rsi_period}</small>
                    </TableHead>
                  )}
                  {displayedOptions.include_macd && (
                    <>
                      <TableHead>MACD</TableHead>
                      <TableHead>Signal</TableHead>
                      <TableHead>Histogram</TableHead>
                    </>
                  )}
                </TableRow>
              </TableHeader>
              <TableBody>
                {result.rows.map((row) => (
                  <TableRow key={row.date}>
                    <TableCell>{row.date}</TableCell>
                    <TableCell>{display(row.close)}</TableCell>
                    {displayedOptions.include_sma && (
                      <IndicatorCell row={row} name="sma" />
                    )}
                    {displayedOptions.include_ema && (
                      <IndicatorCell row={row} name="ema" />
                    )}
                    {displayedOptions.include_rsi && (
                      <IndicatorCell row={row} name="rsi" />
                    )}
                    {displayedOptions.include_macd && (
                      <>
                        <IndicatorCell row={row} name="macd" />
                        <IndicatorCell row={row} name="macd_signal" />
                        <IndicatorCell row={row} name="macd_histogram" />
                      </>
                    )}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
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
