# 7. Glossary

[Back to README](../README.md) · [Project overview](01-project-overview.md)

| Term | Plain explanation | Quant Lab example |
| --- | --- | --- |
| API | A defined way for one program to request information from another. | The browser asks the backend for health status. |
| Backend | The server-side program that handles requests and returns data. | The FastAPI application under `backend/src/backend/`. |
| Branch | A named line of Git development. | `git switch -c docs/knowledge-transfer` creates a new branch. |
| Build | Turning source files into output ready to serve. | `pnpm build` type-checks TypeScript and bundles the frontend. |
| Candle | A time-bucketed record describing an instrument's market prices and volume. | A daily candle stores a session date, OHLCV values, and source. |
| CORS | A browser security rule controlling requests between different web origins. | The local frontend uses Vite proxying, so this setup does not need a backend CORS rule. |
| Commit | A recorded Git snapshot of staged changes. | A commit might record the new learning documentation. |
| Component | A reusable React function that describes a piece of the page. | `App` is the main component. |
| Dependency | A library or tool that project code relies on. | React is a frontend runtime dependency; Pytest is a backend development dependency. |
| Endpoint | An API operation identified by an HTTP method and URL path. | `GET /health`. |
| FastAPI | A Python framework for defining HTTP applications and endpoints. | It registers and serves the health route. |
| Frontend | The user-facing code that runs in the browser. | React UI, TypeScript, CSS, and Vite under `frontend/`. |
| Git repository | A directory whose versions and changes are tracked by Git. | The Quant Lab project root. |
| HTTP | The protocol browsers and servers use to exchange requests and responses. | The browser sends `GET /api/health`. |
| JSON | A text format for structured data using objects, arrays, strings, and numbers. | `{"status":"ok","service":"quant-lab-api"}`. |
| OHLCV | Open, high, low, close, and volume fields for a market period. | The daily candles returned by the market data API use this shape. |
| Linter | A tool that flags suspicious or inconsistent code. | ESLint checks the TypeScript frontend; Ruff checks Python. |
| Lockfile | A record of resolved dependency versions for repeatable installs. | `pnpm-lock.yaml` and `uv.lock`. |
| Package | A named collection of code that can be imported or installed. | `backend` is the Python application package; FastAPI is an installed package. |
| Props | Inputs a parent passes to a React component. | Future components can receive a typed status label as a prop. |
| Proxy | An intermediary that receives a request and forwards it elsewhere. | Vite forwards `/api/health` to local FastAPI during development. |
| Pytest | A Python framework for writing and running automated tests. | `test_health.py` checks the endpoint response. |
| Python package | A directory of importable Python modules, usually with package metadata or `__init__.py`. | `backend/src/backend/` is the source package. |
| React | A JavaScript UI library that renders components and updates them when state changes. | It switches the status panel after the API request completes. |
| Remote | A named URL to another Git repository. | `git remote -v` lists remotes; none is currently configured. |
| REST | A style of designing HTTP APIs around resources and standard HTTP methods. | The project currently has a simple health route, not a complete REST resource API. |
| Route | The code that handles requests to a path and method. | The `health` function handles GET `/health`. |
| State | Data that can change while a UI is open and trigger a new render. | `ApiState` in `App.tsx` tracks loading/connected/disconnected. |
| Test | Code that checks whether behavior matches an expectation. | The backend test asserts status 200 and exact JSON. |
| TypeScript | JavaScript with a type system that catches many mistakes before runtime. | `HealthResponse` describes the backend response expected by the UI. |
| Uvicorn | An ASGI server that listens for HTTP requests and runs an ASGI application. | It hosts the FastAPI `app` on `127.0.0.1:8000`. |
| Virtual environment | An isolated Python installation of packages for one project. | `backend/.venv`, created and managed through uv. |
| Vite | Frontend development server and build tool. | It serves the UI and proxies `/api` requests in development. |
| Working tree | The files and edits currently present in the local checkout. | `git status --short` shows untracked or modified files. |
| uv | Python project and environment manager used by this repository. | `uv sync` installs locked dependencies; `uv run pytest` runs tests. |
| pnpm | JavaScript package manager used by the frontend. | `pnpm install --frozen-lockfile` installs frontend packages. |
| WSL2 | Windows Subsystem for Linux version 2, which runs a Linux environment on Windows. | An optional way to use Ubuntu and Linux development commands on Windows. |
