import { useState, type FormEvent } from "react";
import {
  useCandlesQuery,
  useCoverageQuery,
  useHealthQuery,
  useImportHistoryMutation,
  useInstrumentsQuery,
} from "../api/queries";
import type { Instrument, PriceBasis } from "../api/market-data";
import { Button } from "../components/ui/ActionButton";
import { DatasetOverview } from "../components/data/DatasetOverview";
import { Notice } from "../components/ui/Notice";
import { StatusBadge } from "../components/ui/StatusBadge";
import { Input } from "../components/ui/input";
import { DatePickerField } from "../components/forms/DatePickerField";
import { InstrumentCombobox } from "../components/forms/InstrumentCombobox";
import { SelectField } from "../components/forms/SelectField";
import { priceBasisLabel } from "../lib/market-data-labels";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../components/ui/table";

function formatNumber(value: number) {
  return value.toLocaleString(undefined, { maximumFractionDigits: 4 });
}

function MarketDataPage() {
  const healthQuery = useHealthQuery();
  const instrumentsQuery = useInstrumentsQuery();
  const coverageQuery = useCoverageQuery();
  const instruments = instrumentsQuery.data ?? [];
  const [selectedSymbol, setSelectedSymbol] = useState("");
  const [priceBasis, setPriceBasis] = useState<PriceBasis>("adjusted");
  const symbol = selectedSymbol || instruments[0]?.symbol || "";
  const candlesQuery = useCandlesQuery(symbol, priceBasis);
  const importMutation = useImportHistoryMutation();
  const coverage = coverageQuery.data;
  const candles = candlesQuery.data ?? [];
  const importing = importMutation.isPending;
  const [importMessage, setImportMessage] = useState("");
  const [importFailed, setImportFailed] = useState(false);
  const [symbolInput, setSymbolInput] = useState("");
  const [assetType, setAssetType] = useState<Instrument["asset_type"]>("stock");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [dateRangeError, setDateRangeError] = useState("");

  const visibleCandles = candles;

  async function handleImport(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!startDate || !endDate) {
      setDateRangeError("Choose a start and end date.");
      return;
    }
    if (endDate < startDate) {
      setDateRangeError("End date must be on or after the start date.");
      return;
    }
    setDateRangeError("");
    const symbol = symbolInput.trim().toUpperCase();
    setImportFailed(false);
    setImportMessage("Importing historical data…");
    try {
      const result = await importMutation.mutateAsync({
        symbol,
        asset_type: assetType,
        start: startDate,
        end: endDate,
        interval: "1d",
      });
      setSelectedSymbol(result.symbol);
      setPriceBasis(result.price_basis);
      setImportMessage(
        `${result.candles_received} adjusted candles received · ${result.candles_inserted} inserted · ${result.candles_updated} updated · ${result.candles_unchanged} unchanged. Source: ${result.source}. Imported ${new Date(result.imported_at).toLocaleString()}.`,
      );
    } catch (error) {
      setImportFailed(true);
      setImportMessage(
        error instanceof Error ? error.message : "The import failed.",
      );
    }
  }

  const connected = healthQuery.isSuccess;
  const instrumentLabel =
    instruments.length === 1
      ? "1 instrument"
      : `${instruments.length} instruments`;

  return (
    <div className="market-data-page">
      <div className="page-heading">
        <div>
          <p className="eyebrow">
            DATA WORKSPACE <span className="heading-divider">/</span> DAILY
            SERIES
          </p>
          <h1>Market Data</h1>
          <p className="page-description">
            Import and inspect locally stored daily price history.
          </p>
        </div>
        <StatusBadge
          tone={healthQuery.isPending ? "pending" : connected ? "good" : "bad"}
        >
          {healthQuery.isPending
            ? "Checking API"
            : connected
              ? "API connected"
              : "API disconnected"}
        </StatusBadge>
      </div>

      <section
        className="panel connection-panel"
        aria-labelledby="connection-title"
      >
        <div className="connection-copy">
          <span
            className={`connection-symbol ${connected ? "is-good" : healthQuery.isError ? "is-bad" : ""}`}
            aria-hidden="true"
          >
            ⌁
          </span>
          <div>
            <h2 id="connection-title">Local backend</h2>
            <p>
              {healthQuery.isPending
                ? "Checking whether the local API is reachable…"
                : connected
                  ? "The local API is responding and ready for data requests."
                  : healthQuery.error instanceof Error
                    ? healthQuery.error.message
                    : "The local API could not be reached."}
            </p>
          </div>
        </div>
        <div className="connection-actions">
          <code>127.0.0.1:8000</code>
          <Button
            onClick={() => {
              void healthQuery.refetch();
              void instrumentsQuery.refetch();
              void coverageQuery.refetch();
              if (symbol) void candlesQuery.refetch();
            }}
            disabled={healthQuery.isFetching}
          >
            {healthQuery.isFetching ? "Checking…" : "Retry connection"}
          </Button>
        </div>
      </section>

      <section className="panel import-panel" aria-labelledby="import-title">
        <div className="section-heading">
          <div>
            <p className="eyebrow">HISTORICAL DATA</p>
            <h2 id="import-title">Import daily history</h2>
          </div>
          <span className="section-meta">
            Daily interval <span>·</span> {instrumentLabel} stored
          </span>
        </div>
        <form className="import-form" onSubmit={handleImport}>
          <label className="field-label">
            Symbol
            <Input
              className="h-9 bg-input/20"
              required
              maxLength={32}
              value={symbolInput}
              onChange={(event) => setSymbolInput(event.target.value)}
              placeholder="AAPL"
              autoComplete="off"
            />
          </label>
          <SelectField
            label="Asset type"
            value={assetType}
            onValueChange={(value) =>
              setAssetType(value as Instrument["asset_type"])
            }
            options={[
              { value: "stock", label: "Stock" },
              { value: "etf", label: "ETF" },
              { value: "index", label: "Index" },
              { value: "crypto", label: "Cryptocurrency" },
            ]}
          />
          <DatePickerField
            label="Start date"
            value={startDate}
            onChange={(value) => {
              setStartDate(value);
              setDateRangeError("");
            }}
            error={dateRangeError}
          />
          <DatePickerField
            label="End date"
            value={endDate}
            onChange={(value) => {
              setEndDate(value);
              setDateRangeError("");
            }}
            error={dateRangeError}
          />
          <Button variant="primary" type="submit" disabled={importing}>
            {importing ? (
              <>
                <span className="spinner" aria-hidden="true" />
                Importing…
              </>
            ) : (
              "Import history"
            )}
          </Button>
        </form>
        <p className="form-hint">
          Imports are explicit and use the selected date range. No data is
          requested from a provider until you submit.
        </p>
        {importMessage && (
          <Notice
            tone={importFailed ? "error" : importing ? "info" : "success"}
          >
            {importMessage}
          </Notice>
        )}
      </section>

      <DatasetOverview
        coverage={coverage ?? null}
        loading={coverageQuery.isPending}
        error={
          coverageQuery.error instanceof Error
            ? coverageQuery.error.message
            : ""
        }
      />

      <section className="panel history-panel" aria-labelledby="history-title">
        <div className="section-heading history-heading">
          <div>
            <p className="eyebrow">LOCAL STORE</p>
            <h2 id="history-title">Daily candles</h2>
          </div>
          <div className="history-controls">
            <InstrumentCombobox
              label="Instrument"
              value={symbol}
              instruments={instruments}
              disabled={instruments.length === 0}
              className="compact-field"
              onValueChange={(value) => {
                setSelectedSymbol(value);
              }}
            />
            <SelectField
              label="Price basis"
              value={priceBasis}
              disabled={instruments.length === 0}
              className="compact-field"
              onValueChange={(value) => {
                setPriceBasis(value as PriceBasis);
              }}
              options={[
                { value: "adjusted", label: "Adjusted" },
                { value: "unadjusted", label: "Unadjusted" },
              ]}
            />
          </div>
        </div>

        {candlesQuery.isError && (
          <Notice tone="error">
            {candlesQuery.error instanceof Error
              ? candlesQuery.error.message
              : "Could not load candles."}
          </Notice>
        )}
        {candlesQuery.isPending ? (
          <div className="loading-state" role="status">
            <span className="spinner" aria-hidden="true" />
            Loading stored candles…
          </div>
        ) : visibleCandles.length > 0 ? (
          <div
            className="table-scroll"
            role="region"
            aria-label="Daily candle history"
            tabIndex={0}
          >
            <Table
              className="candle-table"
              containerClassName="overflow-visible"
            >
              <TableHeader>
                <TableRow>
                  <TableHead scope="col">Session date</TableHead>
                  <TableHead scope="col">Open</TableHead>
                  <TableHead scope="col">High</TableHead>
                  <TableHead scope="col">Low</TableHead>
                  <TableHead scope="col">Close</TableHead>
                  <TableHead scope="col">Volume</TableHead>
                  <TableHead scope="col" className="text-left">
                    Basis
                  </TableHead>
                  <TableHead scope="col" className="text-left">
                    Source
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {visibleCandles.map((candle) => (
                  <TableRow
                    key={`${candle.symbol}-${candle.interval}-${candle.price_basis}-${candle.session_date}`}
                  >
                    <TableCell className="date-cell">
                      {candle.session_date ?? candle.timestamp_utc}
                    </TableCell>
                    <TableCell>{formatNumber(candle.open)}</TableCell>
                    <TableCell>{formatNumber(candle.high)}</TableCell>
                    <TableCell>{formatNumber(candle.low)}</TableCell>
                    <TableCell>{formatNumber(candle.close)}</TableCell>
                    <TableCell>
                      {candle.volume?.toLocaleString() ?? "—"}
                    </TableCell>
                    <TableCell className="text-left">
                      <span className="basis-tag">
                        {priceBasisLabel(candle.price_basis)}
                      </span>
                    </TableCell>
                    <TableCell className="text-left">{candle.source}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        ) : (
          <div className="empty-state">
            <span className="empty-symbol" aria-hidden="true">
              ▤
            </span>
            <h3>
              {symbol
                ? "No daily history stored"
                : "No instruments in the local store"}
            </h3>
            <p>
              {symbol
                ? `There are no ${priceBasis} daily candles stored for ${symbol}. Import a date range above to add history.`
                : "Import a symbol and date range above to begin building your local history."}
            </p>
          </div>
        )}
        <div className="table-footer">
          <span>
            {visibleCandles.length.toLocaleString()}{" "}
            {visibleCandles.length === 1 ? "record" : "records"}
          </span>
          <span>
            Daily interval <span className="footer-separator">·</span>{" "}
            {priceBasis} prices
          </span>
        </div>
      </section>
    </div>
  );
}

export { MarketDataPage };
