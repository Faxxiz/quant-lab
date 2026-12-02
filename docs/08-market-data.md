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
The provider records its source and validates each returned row before saving.

The provider requests `auto_adjust=True`; imported OHLC values are adjusted and
each candle is labeled `adjusted`. Existing database candles are retained with
their original values and labeled `unadjusted`. Quant Lab does not convert
between these bases. The `price_basis` value is part of candle identity, so both
values for the same instrument, interval, and date can coexist.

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
with source precision or exchange-certified data. Candle reads default to the
adjusted basis for new quantitative research workflows. Use the explicit
`price_basis=unadjusted` filter to inspect original stored prices.

## Provider boundary and import flow

`MarketDataProvider` exposes a source name and a historical-fetch method.
`YFinanceProvider` implements it. The import route validates the request, asks the
provider for candles, normalizes them, then atomically saves instrument metadata,
candles, and an import provenance record in SQLite. The provenance includes the
request range, provider, price basis, import time, and insert/update/unchanged
counts. Candle identity includes instrument, interval, date or timestamp, and
price basis, so an adjusted upsert cannot replace an unadjusted candle. Imports
happen only on explicit POST requests.

An import may cover up to ten calendar years, with an inclusive end date earlier
than the tenth anniversary of the start. For example, 2024-01-01 through
2033-12-31 is accepted and an end date of 2034-01-01 is rejected. For a Feb 29
start, the anniversary is clamped to Feb 28 in the target year, so Feb 27 is the
latest permitted end. Invalid ranges are rejected before contacting the provider.

## Local storage

SQLite is used through Python's standard library. The default database file is
`data/market_data.sqlite`, ignored by Git. Set `QUANT_LAB_DATABASE_PATH` to use a
different local file, which is useful for tests and alternate local layouts.
Instrument metadata, candles, and import records are stored separately. Partial
unique indexes use session date for daily rows or UTC timestamp for intraday
rows, together with price basis. On startup, existing candle tables gain a
`price_basis` column defaulting to `unadjusted`; their stored OHLC values are
unchanged. The unique indexes are recreated to include basis. The migration does
not infer adjusted values or rewrite historical prices.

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

The response reports `import_id`, provider, range, `price_basis`, UTC import time,
and `candles_received`, `candles_inserted`, `candles_updated`, and
`candles_unchanged`. Counts are scoped to the adjusted basis used by new imports.
Repeating an identical request reports the matching candles as unchanged; changed
values at existing adjusted keys count as updated. Non-daily imports and ranges
of ten calendar years or more return HTTP 422; provider or returned-data failures
return HTTP 502.

### Read locally stored data

- `GET /data/instruments` lists known instruments.
- `GET /data/coverage` summarizes stored candle datasets from the local SQLite
  database. Each dataset is grouped by symbol, interval, and price basis, with
  instrument name and asset type attached from instrument metadata. It returns
  candle counts, valid first/last dates, latest import time and source when
  present, and basic quality issue counts. Instruments with no candle rows are
  returned separately. `instrument_count` counts only symbols represented by
  at least one stored dataset; `candle_count` counts all stored candle rows,
  including rows with quality issues.
- `GET /data/candles?symbol=AAPL&interval=1d&price_basis=adjusted&start=2024-01-01&end=2024-01-31`
  returns stored candles, optionally filtered by an inclusive date range and
  price basis. Price basis defaults to `adjusted`.
- `GET /data/imports?symbol=AAPL` returns recent import provenance, optionally
  filtered by symbol. The endpoint returns at most 100 records by default.

An empty result is a valid response. Reading data never triggers an import.

### Dataset coverage and quality

Coverage reads instruments and candles within one SQLite read transaction. The
candle scan is streamed; result datasets and instruments are sorted
deterministically, and Python memory use is bounded by the number of dataset
combinations rather than the number of candle rows. Quality checks, counts, and
valid date boundaries are accumulated in that same pass rather than adding a
second full candle scan. SQLite performs the dataset-scoped import ranking and
join. A composite import index supports selecting the newest provenance record for
each stored symbol/interval/basis. The latest record is selected by
`imported_at`, then `import_id` to break timestamp ties. Import provenance is
never joined across a symbol, interval, or price basis. If a dataset has no
import record, the API reports no import timestamp and falls back to the source
on the candle with the latest valid session date or timestamp. If all dates are
invalid, it uses the source on the row with the greatest SQLite row id.

The endpoint inspects stored rows for:

- Missing or invalid session dates/timestamps and daily/intraday field
  mismatches. Valid intraday instants are normalized to UTC for the displayed
  range. Invalid dates are counted as issues and excluded from that range.
- Missing, non-finite, zero, or negative OHLC prices. The current model requires
  all supported asset types to have finite, strictly positive OHLC values.
- OHLC relationships: high must contain open, close, and low; low must not be
  above open, close, or high.
- Non-finite or negative volume. A null volume remains allowed by the common
  model; provider-specific requirements may be stricter.

Each issue count is the number of rows failing that named check. A single row
can fail multiple OHLC relationships, so summing issue counts does not give the
number of distinct affected candles.

Duplicate candle identities are prevented by SQLite unique indexes scoped to
the daily session date or intraday timestamp plus symbol, interval, and price
basis. The endpoint reports that guarantee as a database constraint; it does
not independently rescan for duplicates. The schema check also requires daily
rows to use `session_date` only and intraday rows to use `timestamp_utc` only.
Calendar-valid dates and values are still checked when coverage is read because
the schema cannot validate those rules.

No detected issue is not a completeness or strategy-suitability claim. Coverage
does not identify missing trading sessions: doing so needs an exchange calendar
and instrument-specific trading rules, so weekends and holidays are not treated
as missing data. The enum and local storage represent daily and common intraday
intervals, but the import endpoint and the sole `yfinance` provider currently
support daily imports only. Other intervals can appear in coverage only if
already written through the storage layer; their import provenance is not
currently produced by an API import workflow. The endpoint does not fetch
external data.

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
the backend and imports adjusted OHLC. Choose a stored symbol and price basis to
inspect its local candles. The backend
does not automatically download data when the app loads.

Tests use a temporary SQLite database and a stub provider; they do not call
Yahoo's endpoints.
