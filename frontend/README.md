# Quant Lab frontend

The React and TypeScript workspace is served by Vite and communicates with the independent FastAPI backend over HTTP. The Overview centers current research progress, candidate outcomes, paper-session health, and stored market-data coverage. Market Data, Scanner, Strategy Lab, Backtesting, Research, and Paper Trading provide focused workflows and diagnostics.

## UI foundations

Reusable primitives live in `src/components/ui`, composed form controls in `src/components/forms`, and dark semantic tokens in `src/styles/tokens.css`. Keep new components consistent with these foundations and preserve the existing dark theme. Date-only inputs use local calendar dates and serialize as `YYYY-MM-DD` without UTC conversion.

The development Vite proxy forwards `/api/*` to the local backend. Production hosting and API routing are not configured. The interface shows only API-returned market data and does not fabricate values.

## Commands

From this directory:

```bash
pnpm lint
pnpm typecheck
pnpm test
pnpm build
```

Playwright E2E is run from the repository root with `pnpm e2e`. It starts a dedicated backend with deterministic provider data and an isolated temporary database. It requires Playwright Chromium and its Linux libraries. Vitest component tests use React Testing Library and MSW; they do not call external services.

See [the project overview](../docs/01-project-overview.md), [market data guide](../docs/08-market-data.md), and [research readiness guide](../docs/09-research-readiness.md) for product limits and data semantics.
