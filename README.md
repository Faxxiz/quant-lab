# Quant Lab

Quant Lab is a local research workspace with a bounded deterministic research agent, historical market data, strategy validation, backtesting, and simulated paper trading. It does not connect to a broker or place real orders. Research metrics are evidence, not forecasts.

## Start locally

Requirements: Python 3.12+, `uv`, Node.js 20.19+ or 22.12+, and pnpm.

```bash
pnpm install --frozen-lockfile
cd backend && uv sync --locked
cd ../frontend && pnpm install --frozen-lockfile
cd .. && pnpm dev
```

Open the Vite URL (normally `http://localhost:5173`). The FastAPI service uses `http://127.0.0.1:8000`. The app stores data in local SQLite at `data/market_data.sqlite` unless `QUANT_LAB_DATABASE_PATH` is set.

## Product boundary

The initial experiment accepts only instruments whose metadata identifies a stock or ETF, USD currency, and recognized US exchange. This is a conservative metadata gate, not independent listing verification: imports currently allow the user to supply listing metadata. Unsupported existing records remain stored but are excluded from research and paper-trading admission. The application does not make automatic provider requests except for explicit imports and scheduled updates for active paper sessions.

No paid data source, cloud service, broker connection, leverage, or live execution is part of development. Numerical calculations and admission checks are deterministic project code, not LLM decisions.

## Validation

```bash
pnpm check
```

This runs backend pytest and Ruff, frontend Vitest and ESLint, TypeScript, the production build, and Playwright E2E. E2E requires a working Playwright Chromium installation.

## Documentation map

- [Project overview and current architecture](docs/01-project-overview.md)
- [Market data, provider limits, and data use](docs/08-market-data.md)
- [Research snapshots, validation, and known limitations](docs/09-research-readiness.md)
- [Development environment and commands](docs/05-development-environment.md)
- [Backend implementation notes](backend/README.md)
- [Frontend implementation notes](frontend/README.md)

The numbered frontend, backend, API, Git, and glossary guides are maintained as focused reference material; open only the page relevant to the task.
