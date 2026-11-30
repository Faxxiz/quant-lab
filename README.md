# Quant Lab

Quant Lab is a local learning and research foundation for quantitative finance. It is being built in small stages so the owner can understand the software and research methods before adding financial features.

It is **not a trading system**. It does not ingest market data, calculate strategies, connect to a broker, or place orders.

## Objectives

Planned long-term work includes market data ingestion and validation, a scanner, strategy research, a backtesting engine, paper trading, risk management, research assistance, and a personal dashboard. These are goals, not features available today. See [the project overview](docs/01-project-overview.md) for the staged plan.

## Current status

Implemented today:

- A React and TypeScript page that checks whether the local API is reachable and lets the user retry.
- A FastAPI `GET /health` endpoint returning `{"status":"ok","service":"quant-lab-api"}`.
- A Vite **development-only** proxy connecting the browser request to the local API.
- A Pytest test for the health endpoint and Ruff configuration for Python checks.

Not implemented: market data, research calculations, persistence, authentication, broker integration, trading, or frontend automated tests.

## Technology

| Technology | Purpose |
| --- | --- |
| React | Builds the browser interface from components. |
| TypeScript | Checks frontend data shapes and code while building. |
| Vite | Runs the frontend development server and creates its production bundle. |
| Python 3.12+ | Backend language. |
| FastAPI | Defines the HTTP API and its routes. |
| Pydantic | Describes and validates the backend health response model. |
| Uvicorn | Runs the FastAPI application as an HTTP server. |
| uv | Creates the Python environment and installs locked dependencies. |
| pnpm | Installs the frontend dependencies from its lockfile. |
| Pytest / Ruff | Run backend tests / lint and formatting checks. |
| Git | Tracks source and documentation changes. |

For explanations of the pieces and vocabulary, start with the [documentation index below](#documentation).

## Architecture

The frontend and backend are separate applications that communicate over HTTP. `frontend/src/api/health.ts` owns the browser request and response checks. During development, Vite forwards `/api/health` to the backend as `/health`. FastAPI returns JSON, and React displays the result. See [frontend/backend communication](docs/04-frontend-backend-communication.md).

The project starts locally without a cloud service or paid external API. It does use installed Python and Node packages. Production hosting has not been configured; the Vite proxy is only for development.

## Repository structure

```text
frontend/
  src/                  React application, API client, and CSS
  package.json          scripts and direct Node dependencies
  pnpm-lock.yaml        exact resolved frontend dependency graph
backend/
  src/backend/          Python package and FastAPI application
  tests/                backend tests
  pyproject.toml        Python requirements and tool configuration
  uv.lock               exact resolved Python dependency graph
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

Run each command from the repository root unless it changes directory:

```bash
cd backend
uv sync
cd ../frontend
pnpm install --frozen-lockfile
```

`uv sync` creates or updates `backend/.venv` from `pyproject.toml` and `uv.lock`. `pnpm install --frozen-lockfile` installs the exact dependency graph recorded in `pnpm-lock.yaml`.

## Start the applications

Open two terminals. Start the backend in the first:

```bash
cd backend
uv run uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Start the frontend in the second:

```bash
cd frontend
pnpm dev
```

Open the local URL printed by Vite, normally `http://localhost:5173`. Both servers must be running for the API status to show as connected. The direct backend health URL is `http://127.0.0.1:8000/health`.

## Checks

Backend commands, from `backend/`:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Frontend commands, from `frontend/`:

```bash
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

## Security and development limits

The app currently binds the backend to loopback (`127.0.0.1`) for local development and has no authentication. Do not expose it to an untrusted network. No real capital, leverage, or live execution is part of development. Future financial calculations must live in tested project code; an LLM must not calculate or execute trades. Research code must guard against look-ahead bias, data leakage, survivorship bias, and overfitting. Do not add paid services, external APIs, or cloud infrastructure without explicit approval.
