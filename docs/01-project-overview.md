# 1. Project overview

[Back to the README](../README.md) · Next: [Frontend explained](02-frontend-explained.md)

## What Quant Lab is

Quant Lab is a personal, local software laboratory for learning quantitative finance and building research tools. It is a foundation, not a functional trading platform. Today, its only user-facing feature is a page that reports whether the local API responds.

The project is built in phases: first establish a dependable local application and API, then add carefully validated data and research tools, and only later investigate paper trading. Live orders, leverage, real capital, paid APIs, and cloud services are outside the current development scope.

## Planned architecture

```mermaid
flowchart LR
    Browser[Browser / React UI] -->|HTTP API| API[FastAPI service]
    API -->|validated candles| Data[(local SQLite store)]
    Data --> Research[future research and backtesting code]
    Research --> UI[future research results for the UI]
```

The diagram shows the current browser UI, FastAPI service, and SQLite market data store alongside future research components. Only daily OHLCV retrieval is implemented; there is no research engine yet.

## What each part is for

- **Frontend:** the browser interface. React renders it; TypeScript describes and checks its data; Vite serves it during development.
- **Backend:** the HTTP service in `backend/src/backend/`. FastAPI defines routes such as `/health`; Uvicorn runs the service.
- **Data storage:** local SQLite persistence for instrument metadata and normalized candles. Generated database files remain ignored by Git.
- **Research engine:** future Python code for validating observations, testing hypotheses, and measuring results. `research/` and `strategies/` are currently empty placeholders, not working engines.

Keeping the frontend and backend separate makes the HTTP contract explicit. The browser does not import Python code, and the backend does not depend on React. See [communication details](04-frontend-backend-communication.md).

## Implemented versus planned

| Area | Exists today | Planned work |
| --- | --- | --- |
| User interface | Dark status page with loading, connected, disconnected, and retry states | Personal research dashboard when useful modules exist |
| API | Health endpoint; explicit import and read endpoints for market data | Research endpoints, each with tests and clear contracts |
| Data | Explicit yfinance daily OHLCV import; validated, idempotent local SQLite storage | Intraday ingestion, source comparison, and larger-scale research data |
| Research | No calculations or strategies | Reproducible research and backtesting with bias controls |
| Execution | No broker connection or order logic | Paper-only exploration would require explicit design and risk controls |

## Why local first

Local development keeps the first system small and understandable. It avoids cloud accounts and costs, reduces the amount of sensitive data sent elsewhere, and makes it easier to inspect what the code does. The development proxy is not a production deployment configuration.
