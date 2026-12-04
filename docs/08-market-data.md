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

Adjusted history is not point-in-time data. A provider may revise historical
adjusted prices based on corporate actions that occur after a candle's date.
The current dataset does not preserve the adjustment factors or the values as
they were known on each historical date. Treat adjusted prices as a convenient
historical display basis only; they are not established as suitable for
point-in-time backtesting. Future backtesting work must define and validate a
data policy that avoids using information unavailable at the simulated time.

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

An `Instrument` has a stable internal `instrument_id` and a human-readable project
symbol, optional name, asset type, exchange, currency, and provider-specific
identifier mappings. A symbol is not globally unique: separate listings can share
the same display symbol. Provider mappings retain the provider name and exact
provider symbol; exchange identifiers are included when available. Missing
exchange identifiers are represented explicitly in the mapping's uniqueness rule
and are not inferred. Requests that cannot resolve a symbol or provider mapping
to one instrument fail with HTTP 409 rather than choosing an arbitrary listing.
A `Candle` records its instrument ID (and a display-symbol snapshot), interval,
OHLC, optional volume, and data source.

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

`MarketDataProvider` exposes a source name, effective request parameters, and a
historical-fetch method.
`YFinanceProvider` implements it. The import route validates the request, asks the
provider for candles, normalizes them, then atomically saves instrument metadata,
candles, and an import provenance record in SQLite. The import record includes the
request range, provider, provider-specific symbol, effective provider parameter
snapshot, price basis, import time, and insert/update/unchanged counts. The
snapshot records data-affecting parameters actually passed at the provider
boundary; secrets and unrelated runtime state are excluded. Candle identity
includes internal instrument ID, interval, date or timestamp, and price basis, so
an adjusted upsert cannot replace an unadjusted candle. Imports happen only on
explicit POST requests.

Each candle stores `created_import_id` and `last_updated_import_id`. A newly
inserted candle points both fields to the import that inserted it. An import is
considered to change a stored candle when any stored OHLCV value **or its source
name** differs: the update count increases, the creator remains unchanged, and
the latest-updater reference advances. An identical OHLCV-and-source row is
unchanged and keeps both references. A source-only change therefore counts as an
update and advances last-updated provenance. Legacy candles retain NULL creator
and updater references when their exact historical import cannot be proved.
Legacy import records likewise retain unknown provider parameters as NULL; no
lineage is inferred from overlapping date ranges.

An import may cover up to ten calendar years, with an inclusive end date earlier
than the tenth anniversary of the start. For example, 2024-01-01 through
2033-12-31 is accepted and an end date of 2034-01-01 is rejected. For a Feb 29
start, the anniversary is clamped to Feb 28 in the target year, so Feb 27 is the
latest permitted end. Invalid ranges are rejected before contacting the provider.

## Local storage

SQLite is used through Python's standard library. Schema version 1 introduced
internal instrument IDs, provider identifier mappings, candle-to-import
references, and import parameter snapshots. Its one-time v0 migration runs in a
SQLite transaction, preserves legacy instrument, candle, and import IDs where
they exist, assigns one stable ID per existing instrument, and associates legacy
rows through their existing symbol foreign-key relationship. Historical candle
lineage and unavailable provider parameters remain unknown. A duplicate
unresolvable provider mapping causes migration failure and rollback instead of
merging listings. Opening a database at the current schema version is idempotent.
Schema version 2 added versioned strategy definitions. Schema version 3 added
immutable dataset snapshot manifests and durable research-run records; snapshots
contain exact candle payloads so later imports cannot alter previously captured
inputs. See [Research Readiness](09-research-readiness.md).

Before a migration or schema upgrade, stop the application and make a consistent
backup of the local database. For example, use SQLite's online backup API (or
`sqlite3 data/market_data.sqlite ".backup 'data/market_data.sqlite.backup'"`)
rather than copying a database while it may be receiving writes. Preserve the
backup until migration checks pass. Recovery is to stop the application, retain
the failed database for diagnosis, and restore the backup to the configured path;
the migration transaction leaves the original schema/data intact on failure.
Migration tests use temporary SQLite files and never the normal development
database.

The default database file is
`data/market_data.sqlite`, ignored by Git. Set `QUANT_LAB_DATABASE_PATH` to use a
different local file, which is useful for tests and alternate local layouts.
Instrument metadata, provider identifier mappings, candles, and import records
are stored separately. Partial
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

- `GET /data/instruments` lists known instruments, including `instrument_id` and
  provider mappings.
- `GET /data/coverage` summarizes stored candle datasets from the local SQLite
  database. Each dataset is grouped by instrument ID, interval, and price basis,
  with
  instrument name and asset type attached from instrument metadata. It returns
  candle counts, valid first/last dates, latest import time and source when
  present, and basic quality issue counts. Instruments with no candle rows are
  returned separately. `instrument_count` counts only symbols represented by
  at least one stored dataset; `candle_count` counts all stored candle rows,
  including rows with quality issues.
- `GET /data/candles?instrument_id=1&interval=1d&price_basis=adjusted&start=2024-01-01&end=2024-01-31`
  returns stored candles, optionally filtered by an inclusive date range and
  price basis. Price basis defaults to `adjusted`. Existing symbol-only requests
  remain supported when the symbol identifies one instrument; ambiguous symbols
  return HTTP 409 and require `instrument_id`.
- `GET /data/imports?instrument_id=1` returns recent import provenance; an
  unambiguous `symbol` filter remains supported. The endpoint returns at most 100
  records by default.

An empty result is a valid response. Reading data never triggers an import.

### Technical indicators and scanner

`GET /data/scanner?instrument_id=1&interval=1d&price_basis=adjusted` calculates
indicators from stored daily closes only. It never contacts the market data
provider. A symbol-only request remains supported when unambiguous; ambiguous
symbols return HTTP 409. Price basis defaults to adjusted and can be set to
`unadjusted`.
Optional inclusive `start` and `end` dates filter displayed rows; `sort_by`
accepts `date`, `close`, and the calculated indicator fields. `sort_direction`
is `asc` or `desc`. Date defaults to descending. Indicator sort values that are
null (including warm-up and calculation-error rows) sort last in either
direction; equal values use ascending date as a stable tie-breaker. `page`
defaults to 1 and `page_size` defaults to 50 (maximum 500). The response includes
`total_rows`, the effective page and page size, and the effective sort settings;
an out-of-range page is clamped to the last available page (or page 1 for an
empty result).
Optional `include_sma`, `include_ema`, `include_rsi`, and `include_macd` flags
select output columns. Periods are validated from 1 to 500. Defaults are SMA 20,
EMA 20, RSI 14, and MACD 12/26/9 (fast/slow/signal).

SMA is the arithmetic mean of the current close and preceding `period-1`
closes; it first appears at zero-based index `period-1`. EMA uses
`alpha=2/(period+1)`, seeds with the SMA of the first `period` closes, and then
uses `EMA[t]=alpha*close[t]+(1-alpha)*EMA[t-1]`; it first appears at
`period-1`. RSI uses close-to-close changes, seeds average gain and loss with
the arithmetic means of the first `period` changes, then applies Wilder's
recurrence `(previous*(period-1)+current)/period`. Its first value appears at
index `period`. RSI is `100 - 100/(1 + average_gain/average_loss)`; both averages
zero yields 50, zero loss yields 100, and zero gain yields 0.

MACD is the EMA(fast) minus EMA(slow), with both EMAs using the initialization
above. Fast must be less than slow. The signal is an EMA of available MACD
values, SMA-seeded over its first `signal_period` values. The histogram is
MACD minus signal. MACD first appears at `slow_period-1`; signal and histogram
first appear at `slow_period+signal_period-2`. Warm-up outputs are JSON `null`.
No missing values are filled; model-invalid stored prices cannot be used as
calculation inputs. Each date's result depends only on closes through that date.

Each scanner row also returns an `availability` map for its selected indicator
values. `warm_up` marks indexes before the formula's first expected result;
`available` means a finite value was calculated; `calculation_error` means the
series had no finite value at or after its expected start. An invalid stored
candle causes a distinct scanner data-validation error instead of being called
warm-up. Stored candles require a close, so a missing close cannot form a row.
Rows only represent dates present in storage. The scanner has no exchange
calendar and therefore cannot classify absent dates as missing trading data.

The response carries instrument data, interval, selected basis, effective
parameters, formula conventions, pagination metadata, and rows with date, close,
and the requested indicator values. Indicators are calculated over the full
chronological history for the selected instrument and basis before date filtering,
sorting, and pagination, so a displayed range does not reset warm-up. The Market
Scanner page exposes these filters and displays one bounded page of local
results. Indicators describe past prices; they are not trading recommendations
or signals.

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
never joined across an instrument ID, interval, or price basis. If a dataset has no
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
the daily session date or intraday timestamp plus instrument ID, interval, and price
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
