# Quant Lab backend

The backend is a local Python 3.12+ service built with FastAPI. Its current API has one implemented endpoint: `GET /health`, which returns:

```json
{"status":"ok","service":"quant-lab-api"}
```

FastAPI defines the application and route; Uvicorn runs the HTTP server. There is no database, market data integration, authentication, financial calculation, broker connection, or order execution. Data and research endpoints are future work.

## Commands

Run every command below from the `backend/` directory (the directory containing `pyproject.toml` and `uv.lock`). Install/sync dependencies once with:

```bash
uv sync
```

Start the API locally:

```bash
uv run uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Run the backend tests and code checks:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

The health test uses FastAPI's in-process test client and checks both the HTTP status and response JSON. Ruff checks Python lint rules and formatting.

## Learn more

- [Project README](../README.md)
- [Backend implementation explained](../docs/03-backend-explained.md)
- [How the frontend and backend communicate](../docs/04-frontend-backend-communication.md)
- [Development environment and commands](../docs/05-development-environment.md)
