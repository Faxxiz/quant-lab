# Quant Lab frontend

The frontend is a React + TypeScript application served and built with Vite. Its current interface shows whether the local FastAPI backend is reachable. It includes loading, connected, disconnected, and retry states; it is not a trading dashboard and has no charts, market data, or strategy widgets.

## Backend status check

`src/api/health.ts` sends `GET /api/health` and checks the HTTP status and required JSON fields. `src/App.tsx` displays the result. While running in development, Vite proxies `/api/*` to `http://127.0.0.1:8000` and removes the `/api` prefix, so the backend receives `GET /health`.

This proxy is a Vite development-server setting only. Production hosting and API routing have not been configured. Both the Vite server and the backend must be running for the interface to show a healthy connection.

## Commands

Run commands from the `frontend/` directory (the directory containing `package.json` and `pnpm-lock.yaml`). Install dependencies with:

```bash
pnpm install --frozen-lockfile
```

Start the development server:

```bash
pnpm dev
```

Run linting and create a production bundle:

```bash
pnpm lint
pnpm build
```

The build runs the TypeScript project checks before Vite creates the bundle. No frontend automated test command is currently configured.

## Planned work

Market data views, scanner results, portfolio displays, strategy tools, charts, and other research UI are not implemented. The UI should grow alongside real, tested backend and research capabilities rather than displaying fabricated data.

## Learn more

- [Project README](../README.md)
- [Frontend implementation explained](../docs/02-frontend-explained.md)
- [How the frontend and backend communicate](../docs/04-frontend-backend-communication.md)
- [Development environment and commands](../docs/05-development-environment.md)
