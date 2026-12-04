# Quant Lab frontend

The frontend is a React + TypeScript application served and built with Vite. It shows whether the local FastAPI backend is reachable and includes a small daily market history view. New imports use adjusted OHLC; stored candles can be viewed using the adjusted or unadjusted basis, and import counts/time are shown after completion. It is not a trading dashboard and has no charts or strategy tools.

## UI foundations

The shared interface uses shadcn/ui source components backed by Base UI and
Tailwind CSS v4. Component configuration lives in `components.json`; reusable
primitives are in `src/components/ui`, composed form controls are in
`src/components/forms`, and dark semantic tokens are in
`src/styles/tokens.css`. Existing page layout CSS remains in place during the
incremental migration.

Date pickers use local calendar dates and convert to/from `YYYY-MM-DD` without
UTC timestamp conversion, preserving the date-only API contract. Add shadcn
components with `pnpm exec shadcn add <component>` from this directory and keep
component dependencies scoped to components that are actually used.

## Backend status check

`src/api/health.ts` sends `GET /api/health` and checks the HTTP status and required JSON fields. `src/App.tsx` displays the result. While running in development, Vite proxies `/api/*` to `http://127.0.0.1:8000` and removes the `/api` prefix, so the backend receives `GET /health`.

This proxy is a Vite development-server setting only. Production hosting and API routing have not been configured. Both the Vite server and the backend must be running for the interface to show a healthy connection.

## Daily market history

The page can explicitly request a daily history import for a symbol and date
range. The form submits `POST /api/data/import`; it does not run automatically.
Stored instruments and candles are read through `/api/data/instruments` and
`/api/data/candles`. Dataset Overview reads `/api/data/coverage` and shows
stored symbol/interval/price-basis coverage, import provenance, and basic
quality issues from the local database. A clean basic check is not a claim that
a dataset is complete or suitable for a strategy. The frontend displays only
data returned by the local API.
The backend contacts Yahoo Finance on an import request and stores validated
data locally. Review the [market data guide](../docs/08-market-data.md) for
provider and data-use limitations.

## Commands

Run commands from the `frontend/` directory (the directory containing `package.json` and `pnpm-lock.yaml`). Install dependencies with:

```bash
pnpm install --frozen-lockfile
```

Start the development server:

```bash
pnpm dev
```

Run the frontend suites:

```bash
pnpm lint
pnpm typecheck
pnpm test
pnpm e2e
pnpm build
```

Unit and component tests use Vitest, React Testing Library, user-event, and MSW.
Playwright tests start the frontend and an isolated FastAPI E2E entry point.
The E2E server requires `QUANT_LAB_E2E_DATABASE_PATH`; use the root `pnpm e2e`
command, which creates and removes a unique database in the system temporary
directory. The E2E app refuses the normal development database and overrides
the import provider with deterministic local candles, so browser tests never
contact Yahoo Finance.

The production build runs the TypeScript project checks before Vite creates the
bundle. `pnpm test` runs only local frontend tests and does not call external
services.

## Planned work

Intraday imports, portfolio displays, strategy tools, and charts are not implemented. The Market Scanner calculates SMA, EMA, RSI, and MACD from locally stored daily closes through the backend API. It displays no fabricated market values; warm-up observations appear as unavailable.

## Learn more

- [Project README](../README.md)
- [Frontend implementation explained](../docs/02-frontend-explained.md)
- [How the frontend and backend communicate](../docs/04-frontend-backend-communication.md)
- [Development environment and commands](../docs/05-development-environment.md)
