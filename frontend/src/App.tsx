import { useEffect, useState, type FormEvent } from "react";
import { fetchHealth } from "./api/health";
import {
  fetchCandles,
  fetchInstruments,
  importHistory,
  type Candle,
  type Instrument,
  type PriceBasis,
} from "./api/market-data";

type ApiState =
  | { status: "loading" }
  | { status: "connected" }
  | { status: "disconnected"; message: string };

function App() {
  const [apiState, setApiState] = useState<ApiState>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [selectedSymbol, setSelectedSymbol] = useState("");
  const [priceBasis, setPriceBasis] = useState<PriceBasis>("adjusted");
  const [candles, setCandles] = useState<Candle[]>([]);
  const [dataRefresh, setDataRefresh] = useState(0);
  const [dataMessage, setDataMessage] = useState("");
  const [dataLoading, setDataLoading] = useState(false);
  const [importing, setImporting] = useState(false);
  const [importMessage, setImportMessage] = useState("");
  const [symbolInput, setSymbolInput] = useState("");
  const [assetType, setAssetType] = useState<Instrument["asset_type"]>("stock");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    fetchHealth(controller.signal)
      .then(() => setApiState({ status: "connected" }))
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
        setInstruments(items);
        setDataMessage("");
        if (items.length > 0) {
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
    if (!selectedSymbol) return;
    const controller = new AbortController();
    fetchCandles(selectedSymbol, priceBasis, controller.signal)
      .then((items) => {
        setCandles(items);
        setDataMessage("");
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

  async function handleImport(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const symbol = symbolInput.trim().toUpperCase();
    setImporting(true);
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
      const items = await fetchInstruments();
      setInstruments(items);
      setSelectedSymbol(result.symbol);
      setPriceBasis(result.price_basis);
      setDataRefresh((current) => current + 1);
      setImportMessage(
        `${result.candles_received} adjusted candles received: ${result.candles_inserted} inserted, ${result.candles_updated} updated, ${result.candles_unchanged} unchanged (${result.source}, ${new Date(result.imported_at).toLocaleString()}).`,
      );
      setDataMessage("");
    } catch (error) {
      setImportMessage(
        error instanceof Error ? error.message : "The import failed.",
      );
      setDataLoading(false);
    } finally {
      setImporting(false);
    }
  }

  const connected = apiState.status === "connected";
  const visibleCandles = candles.filter(
    (candle) =>
      candle.symbol === selectedSymbol && candle.price_basis === priceBasis,
  );

  return (
    <div className="app-shell">
      <header className="site-header">
        <a className="brand" href="/" aria-label="Quant Lab home">
          <span className="brand-mark" aria-hidden="true">
            Q
          </span>
          <span>Quant Lab</span>
        </a>
        <span className="header-note">LOCAL WORKSPACE</span>
      </header>

      <main className="main-content">
        <section className="intro" aria-labelledby="page-title">
          <p className="eyebrow">Research environment</p>
          <h1 id="page-title">Your research workspace</h1>
          <p className="lede">Personal quantitative research workspace.</p>
        </section>

        <section className="status-panel" aria-labelledby="api-title">
          <div className="panel-heading">
            <div>
              <p className="eyebrow">System status</p>
              <h2 id="api-title">Backend API</h2>
            </div>
            <span
              className={`status-pill ${apiState.status}`}
              role="status"
              aria-live="polite"
            >
              <span className="status-dot" aria-hidden="true" />
              {apiState.status === "loading"
                ? "Checking connection"
                : connected
                  ? "Connected"
                  : "Disconnected"}
            </span>
          </div>

          <div className="status-details">
            <p>
              {apiState.status === "loading"
                ? "Checking whether the local API is reachable…"
                : connected
                  ? "The local API is responding and ready."
                  : apiState.message}
            </p>
            <code>http://127.0.0.1:8000</code>
          </div>

          <div className="panel-footer">
            <span className="connection-note">
              Local development connection
            </span>
            <button
              type="button"
              onClick={() => {
                setApiState({ status: "loading" });
                setAttempt((value) => value + 1);
              }}
              disabled={apiState.status === "loading"}
            >
              {apiState.status === "loading" ? "Checking…" : "Retry connection"}
            </button>
          </div>
        </section>

        <section
          className="market-data-section"
          aria-labelledby="market-data-title"
        >
          <div className="data-section-heading">
            <div>
              <p className="eyebrow">Local data</p>
              <h2 id="market-data-title">Daily market history</h2>
            </div>
            <span className="data-count">{instruments.length} instruments</span>
          </div>

          <form className="import-form" onSubmit={handleImport}>
            <label>
              Symbol
              <input
                required
                maxLength={32}
                value={symbolInput}
                onChange={(event) => setSymbolInput(event.target.value)}
                placeholder="AAPL"
              />
            </label>
            <label>
              Asset type
              <select
                value={assetType}
                onChange={(event) =>
                  setAssetType(event.target.value as Instrument["asset_type"])
                }
              >
                <option value="stock">Stock</option>
                <option value="etf">ETF</option>
                <option value="index">Index</option>
                <option value="crypto">Cryptocurrency</option>
              </select>
            </label>
            <label>
              Start date
              <input
                required
                type="date"
                value={startDate}
                onChange={(event) => setStartDate(event.target.value)}
              />
            </label>
            <label>
              End date
              <input
                required
                type="date"
                value={endDate}
                onChange={(event) => setEndDate(event.target.value)}
              />
            </label>
            <button type="submit" disabled={importing}>
              {importing ? "Importing…" : "Import daily history"}
            </button>
          </form>
          {importMessage && (
            <p className="data-message" role="status">
              {importMessage}
            </p>
          )}

          {instruments.length > 0 && (
            <label className="instrument-picker">
              Stored instrument
              <select
                value={selectedSymbol}
                onChange={(event) => {
                  setCandles([]);
                  setDataMessage("");
                  setDataLoading(true);
                  setSelectedSymbol(event.target.value);
                }}
              >
                {instruments.map((instrument) => (
                  <option key={instrument.symbol} value={instrument.symbol}>
                    {instrument.symbol}
                    {instrument.name ? ` · ${instrument.name}` : ""}
                  </option>
                ))}
              </select>
            </label>
          )}

          {instruments.length > 0 && (
            <label className="instrument-picker">
              Price basis
              <select
                value={priceBasis}
                onChange={(event) => {
                  setCandles([]);
                  setDataMessage("");
                  setDataLoading(true);
                  setPriceBasis(event.target.value as PriceBasis);
                }}
              >
                <option value="adjusted">Adjusted (research default)</option>
                <option value="unadjusted">Unadjusted (original prices)</option>
              </select>
            </label>
          )}

          {dataMessage && (
            <p className="data-error" role="status">
              {dataMessage}
            </p>
          )}
          {dataLoading ? (
            <p className="empty-data">Loading stored candles…</p>
          ) : visibleCandles.length > 0 ? (
            <div className="table-scroll">
              <table className="candle-table">
                <thead>
                  <tr>
                    <th scope="col">Session date</th>
                    <th scope="col">Open</th>
                    <th scope="col">High</th>
                    <th scope="col">Low</th>
                    <th scope="col">Close</th>
                    <th scope="col">Volume</th>
                    <th scope="col">Price basis</th>
                    <th scope="col">Source</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleCandles.map((candle) => (
                    <tr
                      key={`${candle.symbol}-${candle.interval}-${candle.price_basis}-${candle.session_date}`}
                    >
                      <td>{candle.session_date ?? candle.timestamp_utc}</td>
                      <td>{candle.open.toLocaleString()}</td>
                      <td>{candle.high.toLocaleString()}</td>
                      <td>{candle.low.toLocaleString()}</td>
                      <td>{candle.close.toLocaleString()}</td>
                      <td>{candle.volume?.toLocaleString() ?? "—"}</td>
                      <td>{candle.price_basis}</td>
                      <td>{candle.source}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="empty-data">
              {selectedSymbol
                ? "No daily candles are stored for this instrument yet."
                : "Import a symbol and date range to begin."}
            </p>
          )}
        </section>

        <p className="workspace-note">
          No broker connection or live order execution.
        </p>
      </main>

      <footer className="site-footer">
        Quant Lab <span>·</span> Local research only
      </footer>
    </div>
  );
}

export default App;
