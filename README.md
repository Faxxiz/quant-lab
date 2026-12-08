# Quant Lab

## Automatic paper-session market data

While the local API is running, a background scheduler checks daily data for
instruments used by active paper sessions every four hours. Requests end on
the previous local calendar date, so an in-progress daily candle is not imported.
It uses the same yfinance adapter, validation, and SQLite import pipeline as
manual historical imports. A missing or delayed candle is left missing; the scheduler retries
provider failures with bounded backoff and paper trading resumes when imported
candles are available. Market-data ingestion pauses whenever the local
application is stopped and catches up after it starts again. No hosted service
or Codex process is required.

Quant Lab is a local-first foundation for an agent-led quantitative research system. The agent should conduct the quantitative research; the user should supervise its scope, constraints, evidence and consequential actions rather than manually invent strategies.

The current application includes a bounded local autonomous research agent. It generates and evaluates research candidates, while the local scheduler retrieves daily candles for active paper sessions. It does not continuously monitor market conditions, connect to a broker, or place orders. No profitability is assumed or claimed.

## Objectives

Planned work includes stronger holdout isolation and point-in-time datasets. Any eventual execution would require separate authorization and controls. The current agent is deterministic and does not use an LLM. See [the project overview](docs/01-project-overview.md) and [Research Readiness](docs/09-research-readiness.md).

## Current status

Implemented today:

- A React and TypeScript workspace with Market Data, Market Scanner, Strategy Lab, Backtesting and Research Agent pages, plus a shared local API connection status.
- A FastAPI `GET /health` endpoint returning `{"status":"ok","service":"quant-lab-api"}` and local endpoints for market data, scanner results, strategy definitions, dataset snapshots and research run records.
- A Vite **development-only** proxy connecting the browser request to the local API.
- Explicit historical daily OHLCV imports through the `yfinance` adapter, with adjusted prices, validation, local SQLite storage, and import provenance.
- API endpoints to list stored instruments, filter candles by adjusted or unadjusted price basis, and inspect recent imports. Historical imports can be requested manually; active paper sessions also receive scheduled daily updates.
- A local Dataset Overview endpoint and workspace section that summarize stored coverage, matching import provenance, and basic quality issues without fetching external data.
- A basic frontend form to import a requested symbol/date range and inspect stored candles by price basis.
- Market Scanner calculations for SMA, EMA, RSI and MACD over stored daily close values.
- Strategy Lab definitions with typed entry/exit conditions, SQLite persistence, immutable revisions and optimistic edit conflict checks. The current manual editor is optional advanced tooling; it is not the intended research workflow.
- A deterministic agent that selects the largest local daily dataset with at least 300 candles, snapshots at most the latest ten calendar years, generates twelve seeded candidates, creates immutable strategy revisions, runs training and selection experiments, ranks survivors, then evaluates only the top candidate on a final holdout.
- Persistent cycle progress, candidate experiments, cancellation, one-cycle-at-a-time protection within the local API process, and interrupted-run marking after restart. The Research page shows candidate metrics, rejection reasons, rank, holdout status and cycle history.
- Final candidate evaluation through the existing walk-forward validation service with two holdout windows and fee/slippage scenarios. Historical returns are shown as evidence, not forecasts.
- Deterministic backend orchestration and frontend agent-state tests, alongside the existing test suites.
- Pytest coverage for health, validation, storage, and API behavior; Ruff configuration for Python checks.

Not implemented: news ingestion, authentication, broker integration, portfolio-level risk enforcement, or trading execution. Holdout access is controlled by the local orchestration flow, but the shared SQLite store does not enforce a separate access boundary; repeated research cycles and candidate search also leave multiple-testing and overfitting risks. Interrupted cycles are marked failed/interrupted rather than resumed. Local frontend coverage uses Vitest, React Testing Library, and Playwright; see [Local validation](#local-validation).

## Technology

| Technology    | Purpose                                                                                              |
| ------------- | ---------------------------------------------------------------------------------------------------- |
| React         | Builds the browser interface from components.                                                        |
| TypeScript    | Checks frontend data shapes and code while building.                                                 |
| Vite          | Runs the frontend development server and creates its production bundle.                              |
| Python 3.12+  | Backend language.                                                                                    |
| FastAPI       | Defines the HTTP API and its routes.                                                                 |
| Pydantic      | Describes and validates API and market data models.                                                  |
| Uvicorn       | Runs the FastAPI application as an HTTP server.                                                      |
| uv            | Creates the Python environment and installs locked dependencies.                                     |
| yfinance      | Retrieves historical market data from Yahoo Finance's publicly available APIs for personal research. |
| SQLite        | Stores instrument metadata and normalized candles in a local database file.                          |
| pnpm          | Installs the frontend dependencies from its lockfile.                                                |
| concurrently  | Starts both local applications from the root command and coordinates their logs and shutdown.        |
| Pytest / Ruff | Run backend tests / lint and formatting checks.                                                      |
| Git           | Tracks source and documentation changes.                                                             |

For explanations of the pieces and vocabulary, start with the [documentation index below](#documentation).

## Architecture

The frontend and backend are separate applications that communicate over HTTP. Frontend API clients own browser requests and response checks. During development, Vite forwards `/api/*` to FastAPI. The market data route calls a provider adapter, validates normalized candles, and stores them locally in SQLite. See [frontend/backend communication](docs/04-frontend-backend-communication.md) and [the market data guide](docs/08-market-data.md).

The project starts locally without a cloud service or paid external API. An explicit historical import contacts Yahoo Finance through the `yfinance` library; review its personal-use disclaimer and Yahoo's current terms before using downloaded data. Market data is stored in the local SQLite database. Production hosting has not been configured; the Vite proxy is only for development.

## Repository structure

```text
package.json             root development command for both applications
pnpm-lock.yaml           exact root process-runner dependency
frontend/
  src/                  React application, API client, and CSS
  package.json          scripts and direct Node dependencies
  pnpm-lock.yaml        exact resolved frontend dependency graph
backend/
  src/backend/          Python package and FastAPI application
  tests/                backend tests
  pyproject.toml        Python requirements and tool configuration
  uv.lock               exact resolved Python dependency graph
data/                   local SQLite database (contents ignored by Git)
data/raw/               local raw inputs (contents ignored by Git)
data/processed/         local derived data (contents ignored by Git)
research/               future scripts, notes, and experiments
strategies/             future strategy code
docs/                   project and learning documentation
AGENTS.md               contributor and agent constraints
```

## Prerequisites

- Python 3.12 or newer, plus [uv](https://docs.astral.sh/uv/).
- Node.js 20.19+, 22.12+, or a later supported release (required by the locked Vite version), plus pnpm.
- Git to clone and manage the repository.
- A browser for the frontend.

On Windows, using Ubuntu in WSL2 is one workable way to run these local development tools. Cursor and Codex are optional editors/assistants, not runtime requirements. See [development environment](docs/05-development-environment.md).

## Install from a fresh checkout

Prerequisites are Python 3.12+, `uv`, Node.js 20.19+ (or 22.12+), pnpm, and a
browser. These versions support the backend and the Vite version in the frontend
lockfile. WSL2 Ubuntu is supported.

Run the installs from the repository root:

```bash
pnpm install --frozen-lockfile
cd backend && uv sync --locked
cd ../frontend && pnpm install --frozen-lockfile
```

The root install provides the process runner. The frontend and backend installs
use their existing manifests and lockfiles; `uv sync --locked` creates
`backend/.venv` without changing `uv.lock`.

## Start the applications

From the project root, start the FastAPI backend and Vite frontend together:

```bash
pnpm dev
```

Both services' logs appear in the terminal with process labels. Press **Ctrl+C**
once to stop both processes. The individual app commands remain available from
`backend/` and `frontend/` when running a single service.

The frontend is normally at `http://localhost:5173`. The backend is at
`http://127.0.0.1:8000`; its health endpoint is `http://127.0.0.1:8000/health`.

## Market data

Use **Daily market history** in the frontend to explicitly import a symbol and
date range of less than ten calendar years, then select an instrument and price
basis to inspect its stored candles. New imports use adjusted OHLC prices; migrated
local candles remain unadjusted and are preserved separately. The API
equivalent is a manual request to `POST /data/import`, for example:

```bash
curl -X POST http://127.0.0.1:8000/data/import \
  -H 'Content-Type: application/json' \
  -d '{"symbol":"AAPL","asset_type":"stock","interval":"1d","start":"2024-01-01","end":"2024-01-31"}'
```

Read the locally stored data with `GET /data/instruments`,
`GET /data/candles?symbol=AAPL&interval=1d&price_basis=adjusted`, and
`GET /data/imports?symbol=AAPL`. Candle reads default to adjusted; pass
`price_basis=unadjusted` to read original stored prices. The default SQLite database is
`data/market_data.sqlite`; set `QUANT_LAB_DATABASE_PATH` to choose another local
file. Imports never run automatically. See [the market data guide](docs/08-market-data.md)
for response examples, validation rules, provider limitations, and data-use terms.

Open the local URL printed by Vite, normally `http://localhost:5173`. Both servers must be running for the API status to show as connected. The direct backend health URL is `http://127.0.0.1:8000/health`.

## Checks

Backend commands, from the project root:

```bash
cd backend
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Frontend commands, from the project root:

```bash
cd frontend
pnpm lint
pnpm build
```

The frontend has linting and a TypeScript-plus-Vite build; it does not currently have an automated test script.

## Documentation

- [Project overview and roadmap](docs/01-project-overview.md)
- [Frontend explained](docs/02-frontend-explained.md)
- [Backend explained](docs/03-backend-explained.md)
- [Frontend/backend communication](docs/04-frontend-backend-communication.md)
- [Development environment](docs/05-development-environment.md)
- [Git and GitHub](docs/06-git-and-github.md)
- [Glossary](docs/07-glossary.md)
- [Market data layer](docs/08-market-data.md)
- [Research Readiness and dataset snapshots](docs/09-research-readiness.md)

## Security and development limits

The app currently binds the backend to loopback (`127.0.0.1`) for local development and has no authentication. Do not expose it to an untrusted network. The data importer contacts Yahoo only when explicitly requested. Downloaded data remains local and must not be redistributed; review Yahoo's terms. No real capital, leverage, or live execution is part of development. Future financial calculations must live in tested project code; an LLM must not calculate or execute trades. Research code must guard against look-ahead bias, data leakage, survivorship bias, and overfitting. Do not add paid services, cloud services, or subscriptions without explicit approval.

# Local validation

Run the full deterministic local validation suite from the repository root:

```bash
pnpm check
```

It runs backend pytest and Ruff, frontend Vitest and ESLint, TypeScript checks,
the production build, and Playwright E2E tests. The E2E command starts a
dedicated backend entry point with a deterministic provider and a fresh SQLite
database under the system temporary directory; it removes that database when
the run ends. E2E requires Playwright Chromium and its Linux libraries to be
installed locally (`pnpm --dir frontend exec playwright install chromium` and,
on Linux, `pnpm --dir frontend exec playwright install-deps chromium`).

Run one suite with `pnpm test:backend`, `pnpm lint:backend`,
`pnpm test:frontend`, `pnpm lint:frontend`, `pnpm typecheck`, `pnpm build`, or
`pnpm e2e`.
