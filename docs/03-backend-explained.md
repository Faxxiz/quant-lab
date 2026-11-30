# 3. Backend explained

[Project overview](01-project-overview.md) · [Frontend/backend communication](04-frontend-backend-communication.md)

## Backend, API, and HTTP

The **backend** is the program that receives requests from clients and returns data or results. An **API** is the agreed interface for those requests. Quant Lab's API currently has one endpoint: `GET /health`.

**HTTP** is the request/response protocol used by browsers and web servers. `GET` asks to read a resource. A response includes a status code (for example, `200` means success) and a body. Quant Lab sends JSON in that body. **REST** is a set of common conventions for modeling HTTP APIs around resources and methods; this small project follows a simple HTTP route, but does not yet implement a broader REST resource model.

## FastAPI and the health route

**FastAPI** is the Python web framework that defines the application and endpoints. An endpoint is a particular method and path combination. In `backend/src/backend/api/routes/health.py`, `@router.get("/health")` registers a route for GET requests to `/health`.

That file declares `HealthResponse`, a Pydantic model with `status` and `service` string fields. The route returns `HealthResponse(status="ok", service="quant-lab-api")`. FastAPI uses `response_model=HealthResponse` to serialize and validate the response shape. The result is JSON:

```json
{"status":"ok","service":"quant-lab-api"}
```

**Pydantic is used today** for this response model. It is not yet used for a financial input model because no financial endpoints exist.

## Application entry point and server

`backend/src/backend/main.py` creates the FastAPI application, gives it the title `Quant Lab API`, and includes the health router. It is intentionally small: route behavior lives in the route module.

FastAPI and **Uvicorn** have different jobs. FastAPI defines what the application should do when requests arrive. Uvicorn is the ASGI server that listens on a network address, accepts HTTP connections, and passes requests to the FastAPI application. The command `uv run uvicorn backend.main:app ...` tells Uvicorn to import the `app` object from `backend.main` and serve it.

## The `src` package layout

Python code lives in `backend/src/backend/`, with `__init__.py` marking the package. This is called a **src layout**: application code is kept under a dedicated source directory instead of beside project configuration files. It helps distinguish installed package code from tests and configuration. The Pytest configuration adds `src` to its import path so tests can import `backend.main`.

## Project configuration and environment

`backend/pyproject.toml` is the Python project configuration. It declares Python 3.12+, runtime dependencies (FastAPI, Pydantic, Uvicorn), development tools (Pytest, HTTPX, Ruff), and tool settings. `backend/uv.lock` records exact resolved package versions and hashes so `uv sync` can reproduce the environment.

`uv` creates the project's virtual environment, normally `backend/.venv`, and runs commands inside it. A **virtual environment** isolates this project's Python packages from system Python and other projects.

## Tests

`backend/tests/test_health.py` uses FastAPI's `TestClient` to send an in-process GET request to the app. It checks the HTTP status and exact JSON contract. This test does not start a separate Uvicorn process. Run it from `backend/` with `uv run pytest`.

Ruff checks Python style and common errors (`uv run ruff check .`); `uv run ruff format --check .` checks that files match Ruff's formatting. See [development environment](05-development-environment.md) for the command list.

## Adding an endpoint

For a new API capability, create a focused route module under `backend/src/backend/api/routes/`, define request/response models when data has a contract, and add its router to `main.py`. Add a test for the observable HTTP behavior. Keep calculations in tested Python code; do not delegate financial calculations or order decisions to an LLM. No data, strategy, or order endpoint exists today.
