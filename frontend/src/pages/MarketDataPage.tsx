import { useEffect, useMemo, useState, type FormEvent } from "react";
import { fetchHealth } from "../api/health";
import {
  fetchCoverage,
  fetchCandles,
  fetchInstruments,
  importHistory,
  type Candle,
  type Instrument,
  type CoverageResponse,
  type PriceBasis,
} from "../api/market-data";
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

type ApiState =
  | { status: "loading" }
  | { status: "connected" }
  | { status: "disconnected"; message: string };

function formatNumber(value: number) {
  return value.toLocaleString(undefined, { maximumFractionDigits: 4 });
}

function MarketDataPage() {
  const [apiState, setApiState] = useState<ApiState>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [selectedSymbol, setSelectedSymbol] = useState("");
  const [priceBasis, setPriceBasis] = useState<PriceBasis>("adjusted");
  const [candles, setCandles] = useState<Candle[]>([]);
  const [dataRefresh, setDataRefresh] = useState(0);
  const [coverage, setCoverage] = useState<CoverageResponse | null>(null);
  const [coverageLoading, setCoverageLoading] = useState(true);
  const [coverageError, setCoverageError] = useState("");
  const [dataMessage, setDataMessage] = useState("");
  const [dataLoading, setDataLoading] = useState(false);
  const [importing, setImporting] = useState(false);
  const [importMessage, setImportMessage] = useState("");
  const [importFailed, setImportFailed] = useState(false);
  const [symbolInput, setSymbolInput] = useState("");
  const [assetType, setAssetType] = useState<Instrument["asset_type"]>("stock");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [dateRangeError, setDateRangeError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    fetchHealth(controller.signal)
      .then(() => {
        if (!controller.signal.aborted) setApiState({ status: "connected" });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setApiState({
          status: "disconnected",
          message:
            error instanceof Error
              ? error.message
              : "An unexpected error occurred.",
        });
      });
    return () => controller.abort();
  }, [attempt]);

  useEffect(() => {
    const controller = new AbortController();
    fetchInstruments(controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return;
        setInstruments(items);
        setDataMessage("");
        if (items[0]) {
          setDataLoading(true);
          setSelectedSymbol((current) => current || items[0].symbol);
        }
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setDataMessage(
            error instanceof Error
              ? error.message
              : "Could not load instruments.",
          );
        }
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    fetchCoverage(controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) {
          setCoverage(result);
          setCoverageError("");
        }
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setCoverageError(
            error instanceof Error
              ? error.message
              : "Could not load dataset coverage.",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setCoverageLoading(false);
      });
    return () => controller.abort();
  }, [dataRefresh]);

  useEffect(() => {
    if (!selectedSymbol) return;
    const controller = new AbortController();
    fetchCandles(selectedSymbol, priceBasis, controller.signal)
      .then((items) => {
        if (!controller.signal.aborted) setCandles(items);
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setDataMessage(
            error instanceof Error ? error.message : "Could not load candles.",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setDataLoading(false);
      });
    return () => controller.abort();
  }, [selectedSymbol, priceBasis, dataRefresh]);

  const visibleCandles = useMemo(
    () =>
      candles.filter(
        (candle) =>
          candle.symbol === selectedSymbol && candle.price_basis === priceBasis,
      ),
    [candles, selectedSymbol, priceBasis],
  );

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
    setImporting(true);
    setImportFailed(false);
    setDataLoading(true);
    setImportMessage("Importing historical data…");
    try {
      const result = await importHistory({
        symbol,
        asset_type: assetType,
        start: startDate,
        end: endDate,
        interval: "1d",
      });
      setCoverageLoading(true);
      setDataRefresh((current) => current + 1);
      const items = await fetchInstruments();
      setInstruments(items);
      setSelectedSymbol(result.symbol);
      setPriceBasis(result.price_basis);
      setImportMessage(
        `${result.candles_received} adjusted candles received · ${result.candles_inserted} inserted · ${result.candles_updated} updated · ${result.candles_unchanged} unchanged. Source: ${result.source}. Imported ${new Date(result.imported_at).toLocaleString()}.`,
      );
      setDataMessage("");
    } catch (error) {
      setImportFailed(true);
      setImportMessage(
        error instanceof Error ? error.message : "The import failed.",
      );
      setDataLoading(false);
    } finally {
      setImporting(false);
    }
  }

  const connected = apiState.status === "connected";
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
          tone={
            apiState.status === "loading"
              ? "pending"
              : connected
                ? "good"
                : "bad"
          }
        >
          {apiState.status === "loading"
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
            className={`connection-symbol ${connected ? "is-good" : apiState.status === "disconnected" ? "is-bad" : ""}`}
            aria-hidden="true"
          >
            ⌁
          </span>
          <div>
            <h2 id="connection-title">Local backend</h2>
            <p>
              {apiState.status === "loading"
                ? "Checking whether the local API is reachable…"
                : connected
                  ? "The local API is responding and ready for data requests."
                  : apiState.message}
            </p>
          </div>
        </div>
        <div className="connection-actions">
          <code>127.0.0.1:8000</code>
          <Button
            onClick={() => {
              setApiState({ status: "loading" });
              setAttempt((value) => value + 1);
              setCoverageLoading(true);
              setDataRefresh((value) => value + 1);
            }}
            disabled={apiState.status === "loading"}
          >
            {apiState.status === "loading" ? "Checking…" : "Retry connection"}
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
        coverage={coverage}
        loading={coverageLoading}
        error={coverageError}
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
              value={selectedSymbol}
              instruments={instruments}
              disabled={instruments.length === 0}
              className="compact-field"
              onValueChange={(value) => {
                setCandles([]);
                setDataMessage("");
                setDataLoading(true);
                setSelectedSymbol(value);
              }}
            />
            <SelectField
              label="Price basis"
              value={priceBasis}
              disabled={instruments.length === 0}
              className="compact-field"
              onValueChange={(value) => {
                setCandles([]);
                setDataMessage("");
                setDataLoading(true);
                setPriceBasis(value as PriceBasis);
              }}
              options={[
                { value: "adjusted", label: "Adjusted" },
                { value: "unadjusted", label: "Unadjusted" },
              ]}
            />
          </div>
        </div>

        {dataMessage && <Notice tone="error">{dataMessage}</Notice>}
        {dataLoading ? (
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
              {selectedSymbol
                ? "No daily history stored"
                : "No instruments in the local store"}
            </h3>
            <p>
              {selectedSymbol
                ? `There are no ${priceBasis} daily candles stored for ${selectedSymbol}. Import a date range above to add history.`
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
