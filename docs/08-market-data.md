# Market data layer

[Project overview](01-project-overview.md) · [Backend explained](03-backend-explained.md)

## Scope and provider

Quant Lab's first data integration retrieves historical daily OHLCV candles when
the user explicitly submits `POST /data/import`. The API does not poll, schedule,
or import data in the background. The initial adapter uses `yfinance` and Yahoo
Finance public endpoints. Provider-specific request and response handling stays
under `backend/src/backend/data/providers/`; application code depends on the
`MarketDataProvider` contract.

`yfinance` is an open-source interface, is not affiliated with or endorsed by
Yahoo, and describes its use as intended for personal research and education.
It uses Yahoo's publicly available APIs rather than a stable, official data API;
Yahoo can change availability, throttling, symbols, and returned data without
notice. A successful response is not a guarantee of completeness or accuracy.
The library defaults to automatically adjusting OHLC values, so this implementation
explicitly requests `auto_adjust=False` to keep its stored price convention clear.
It records the provider as provenance and validates each row before saving.

The `yfinance` disclaimer directs users to Yahoo's terms for rights to the data.
Yahoo's terms restrict commercial use and redistribution, and contain restrictions
on building databases or data feeds that compete with or substitute for Yahoo's
services. Local storage in Quant Lab does not grant additional rights. Review
the current [Yahoo Terms of Service](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html)
for the intended use; do not redistribute downloaded data. See the
[yfinance disclaimer](https://ranaroussi.github.io/yfinance/index.html).

For this first release, use a small number of symbols and daily history. The
provider supports other intervals in principle, but the import endpoint currently
rejects anything except daily candles. Yahoo documents that daily history dates
use an inclusive `start` and exclusive `end`; the adapter advances the requested
inclusive end date by one day. Yahoo's intraday history is restricted to the most
recent 60 days, another reason to keep intraday retrieval for a later step.

## Data model and validation

An `Instrument` records the project's symbol, optional name, asset type, exchange,
currency, and provider-specific symbol. A `Candle` records instrument symbol,
interval, OHLC, optional volume, and data source.

Daily candles have a `session_date` and no timestamp. Intraday candles have an
aware `timestamp_utc` and no session date; the model normalizes that instant to
UTC. Keeping these fields separate avoids inventing a UTC time for an exchange's
daily session. The interval enum already names common intraday intervals so the
model and SQLite schema can grow without changing the daily date convention.

Validation rejects missing required fields, non-finite or non-positive prices,
OHLC relationships where high/low do not contain open and close, negative or
non-finite volume, naive intraday timestamps, and duplicate instrument/interval/
date keys. Missing volume is allowed in the common model for instruments where
volume is not meaningful; the initial provider rejects missing volume for stocks,
ETFs, and crypto. Valid out-of-order provider rows are sorted chronologically.
There is no forward filling or fabrication of missing market sessions.

The stored OHLC fields use floating-point values returned by the source. They are
for research display and future analysis; display rounding must not be confused
with source precision or exchange-certified data.

## Provider boundary and import flow

`MarketDataProvider` exposes a source name and a historical-fetch method.
`YFinanceProvider` implements it. The import route validates the request, asks the
provider for candles, normalizes them, saves instrument metadata, and upserts
candles in SQLite. An upsert makes repeated imports idempotent by replacing a
candle with the same instrument, interval, and session date rather than inserting
a duplicate. Imports happen only on explicit POST requests.

## Local storage

SQLite is used through Python's standard library. The default database file is
`data/market_data.sqlite`, ignored by Git. Set `QUANT_LAB_DATABASE_PATH` to use a
different local file, which is useful for tests and alternate local layouts.
Instrument metadata and candles are stored separately. Partial unique indexes
use session date for daily rows and UTC timestamp for intraday rows.

SQLite is sufficient for the current single-user, local workflow and supports
idempotent updates. Parquet or DuckDB can be evaluated if later research workloads
need columnar scans over large histories; neither is needed for this first flow.

## HTTP API

All routes are served by FastAPI and are available through the Vite `/api` proxy
in development.

### Explicit historical import

`POST /data/import` accepts an instrument, an interval, and an inclusive date
range. `provider_symbol` defaults to `symbol`.

```json
{
  "symbol": "AAPL",
  "provider_symbol": "AAPL",
  "asset_type": "stock",
  "interval": "1d",
  "start": "2024-01-01",
  "end": "2024-01-31"
}
```

The response reports the provider, range, received candle count, and saved count.
Repeated requests are permitted and idempotent. Non-daily imports currently
return HTTP 422; provider or returned-data failures return HTTP 502.

### Read locally stored data

- `GET /data/instruments` lists known instruments.
- `GET /data/candles?symbol=AAPL&interval=1d&start=2024-01-01&end=2024-01-31`
  returns stored candles, optionally filtered by an inclusive date range.

An empty result is a valid response. Reading data never triggers an import.

## Local workflow

From `backend/`, install the locked dependencies and run the backend:

```bash
uv sync --locked
uv run uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

From `frontend/`, run the interface:

```bash
pnpm dev
```

Enter a symbol and dates in the Daily market history section, then select
**Import daily history**. This sends an explicit POST request to Yahoo through
the backend. Choose a stored symbol to inspect its local candles. The backend
does not automatically download data when the app loads.

Tests use a temporary SQLite database and a stub provider; they do not call
Yahoo's endpoints.
