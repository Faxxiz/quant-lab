# 1. Project overview

[Back to the README](../README.md) · Next: [Frontend explained](02-frontend-explained.md)

## What Quant Lab is

Quant Lab is a personal, local software laboratory for learning quantitative finance and building research tools. It is a foundation, not a functional trading platform. Today, its only user-facing feature is a page that reports whether the local API responds.

The project is built in phases: first establish a dependable local application and API, then add carefully validated data and research tools, and only later investigate paper trading. Live orders, leverage, real capital, paid APIs, and cloud services are outside the current development scope.

## Planned architecture

```mermaid
flowchart LR
    Browser[Browser / React UI] -->|HTTP API| API[FastAPI service]
    API -->|future validated inputs| Data[(future local data store)]
    Data --> Research[future research and backtesting code]
    Research --> UI[future research results for the UI]
```

The diagram shows intended future pieces. Only the browser UI, FastAPI service, and their health check exist now. There is no data store or research engine yet.

## What each part is for

- **Frontend:** the browser interface. React renders it; TypeScript describes and checks its data; Vite serves it during development.
- **Backend:** the HTTP service in `backend/src/backend/`. FastAPI defines routes such as `/health`; Uvicorn runs the service.
- **Data storage:** a future place for source and derived datasets. `data/raw/` and `data/processed/` currently contain only `.gitkeep` markers. They are not databases or ingestion pipelines.
- **Research engine:** future Python code for validating observations, testing hypotheses, and measuring results. `research/` and `strategies/` are currently empty placeholders, not working engines.

Keeping the frontend and backend separate makes the HTTP contract explicit. The browser does not import Python code, and the backend does not depend on React. See [communication details](04-frontend-backend-communication.md).

## Implemented versus planned

| Area | Exists today | Planned work |
| --- | --- | --- |
| User interface | Dark status page with loading, connected, disconnected, and retry states | Personal research dashboard when useful modules exist |
| API | `GET /health` returns a small JSON response | Data and research endpoints, each with tests and clear contracts |
| Data | Empty raw and processed directory markers; Git ignores generated contents | Free/local data sources, validation, provenance, and storage decisions |
| Research | No calculations or strategies | Reproducible research and backtesting with bias controls |
| Execution | No broker connection or order logic | Paper-only exploration would require explicit design and risk controls |

## Why local first

Local development keeps the first system small and understandable. It avoids cloud accounts and costs, reduces the amount of sensitive data sent elsewhere, and makes it easier to inspect what the code does. The development proxy is not a production deployment configuration.
