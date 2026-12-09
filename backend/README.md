# Quant Lab backend

The backend is a local Python 3.12+ service built with FastAPI. It exposes a health endpoint and local market data endpoints. `GET /health` returns:

```json
{ "status": "ok", "service": "quant-lab-api" }
```

FastAPI defines the local API and routes; Uvicorn runs the HTTP server. The backend includes deterministic research, validation, backtesting, and simulated paper trading. There is no authentication, broker connection, or live order execution.

## Market data

The market data layer uses a provider interface with an initial `yfinance`
adapter, validates historical daily OHLCV rows, and stores them in SQLite. An
import runs only after an explicit `POST /data/import` request. Data can be read
with `GET /data/instruments` and `GET /data/candles`. The default SQLite file is
`../data/market_data.sqlite` from the repository root; set
`QUANT_LAB_DATABASE_PATH` to choose another local path. Imports are idempotent.
`GET /data/coverage` summarizes locally stored datasets, latest matching import
provenance, and basic deterministic quality checks. It reads SQLite only and
does not contact the provider. Coverage limitations and check semantics are
documented in the [market data guide](../docs/08-market-data.md).

## Strategy Lab

`/strategies` stores instrument-independent strategy definitions in SQLite.
Definitions select an interval, price basis, direction, and separate entry and
exit groups. Groups contain `all` or `any` comparisons for Close, SMA, EMA, RSI,
and MACD series. They are typed JSON definitions; they do not contain code.

The schema is version 3. Strategy edits append immutable definition revisions;
`If-Match` on `PUT /strategies/{strategy_id}` supplies the expected current
revision and stale writes receive HTTP 409. `DELETE` archives the strategy and
retains all revisions. `GET /strategies/{strategy_id}/revisions/{revision}`
retrieves a specific saved definition.

`/research/datasets/snapshots` stores canonical manifests containing the exact
selected candles, instrument and import metadata, and quality warnings. A SHA-256
content hash is verified on retrieval. Snapshots preserve the captured values
when later imports update source candles. `/research/runs` stores durable run
configuration, optional exact strategy revision, lifecycle timestamps, warnings,
validation metadata, and structured results. `POST /research/backtests` runs
the deterministic daily-bar engine against a verified snapshot and exact
strategy revision, then persists results on that research run. Backtests require
one daily instrument, a long-only strategy, matching price basis, and explicit
capital, sizing, fee, slippage, and quantity-precision settings. Unadjusted OHLC
is the execution-oriented basis; adjusted OHLC is labelled as a research
simulation. See the [Research Readiness guide](../docs/09-research-readiness.md)
for source limitations and future point-in-time Global Intelligence provenance.

Comparison operators use the current observation. `crosses_above` is previous
value less than or equal to the threshold and current value strictly greater;
`crosses_below` is previous greater than or equal and current strictly less.
An unavailable current or required previous indicator value is unevaluable;
indicator warm-up is not a true or false signal. The backtesting engine uses
these same conditions and indicators with next-observed-open fills, long-only
cash accounting, and configured costs; it does not support live execution.

Yahoo's public API availability and limits can change. `yfinance` states it is
intended for personal research and education; Yahoo's terms govern downloaded
data and restrict redistribution and some database/feed uses. Read the
[market data guide](../docs/08-market-data.md) before importing data.

## Commands

Run every command below from the `backend/` directory (the directory containing `pyproject.toml` and `uv.lock`). Install/sync dependencies once with:

```bash
uv sync
```

Start the API locally:

```bash
uv run uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Run the backend tests and code checks:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Tests use temporary databases and provider stubs; they do not make market data
requests.

The health test uses `httpx.AsyncClient` with `ASGITransport` to send an in-process request to the FastAPI app; it checks the HTTP status and response JSON without starting Uvicorn. Ruff checks Python lint rules and formatting.

## Learn more

- [Project README](../README.md)
- [Backend implementation explained](../docs/03-backend-explained.md)
- [How the frontend and backend communicate](../docs/04-frontend-backend-communication.md)
- [Development environment and commands](../docs/05-development-environment.md)
