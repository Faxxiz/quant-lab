# Quant Lab backend

The backend is a local Python 3.12+ service built with FastAPI. It exposes a health endpoint and local market data endpoints. `GET /health` returns:

```json
{ "status": "ok", "service": "quant-lab-api" }
```

FastAPI defines the application and routes; Uvicorn runs the HTTP server. There is no authentication, financial strategy, broker connection, or order execution.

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
