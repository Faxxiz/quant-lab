# 4. Frontend/backend communication

[Frontend explained](02-frontend-explained.md) · [Backend explained](03-backend-explained.md)

## One health check, step by step

1. The user opens the Vite development URL in a browser. Vite serves the frontend files; React starts from `frontend/src/main.tsx` and renders `App`. React StrictMode may perform an extra effect setup/cleanup cycle during development, so an initial request can be started and then cancelled before the active check. This is a development check, not recurring polling.
2. `App`'s effect calls `fetchHealth` in `frontend/src/api/health.ts`.
3. The API client calls the browser's `fetch('/api/health')`. `fetch` is a browser function that sends an HTTP request and returns a promise for the eventual response.
4. The browser sends that relative URL to the same origin that served the page: Vite.
5. Vite's development proxy in `frontend/vite.config.ts` matches `/api`, forwards the request to `http://127.0.0.1:8000`, and rewrites the path by removing `/api`. The backend therefore receives `GET /health`.
6. Uvicorn accepts the HTTP request and passes it to FastAPI. FastAPI matches the route in `backend/src/backend/api/routes/health.py` and returns the Pydantic response as JSON.
7. The response travels back through Vite to the browser. The API client checks `response.ok`, parses the JSON, and verifies both expected fields.
8. `App` changes React state to connected or disconnected. React renders the corresponding label and message. Retry increments a counter and repeats the same flow.

```mermaid
sequenceDiagram
    actor User
    participant Browser
    participant React as React App
    participant Client as fetchHealth()
    participant Vite as Vite dev server
    participant Uvicorn
    participant FastAPI

    User->>Browser: Open local frontend URL
    Browser->>Vite: GET frontend files
    Vite-->>Browser: HTML, JavaScript, CSS
    Browser->>React: Mount App
    React->>Client: Check health on load
    Client->>Browser: fetch('/api/health')
    Browser->>Vite: GET /api/health
    Note over Vite: Rewrite /api/health to /health
    Vite->>Uvicorn: GET /health
    Uvicorn->>FastAPI: Dispatch request
    FastAPI-->>Uvicorn: HealthResponse
    Uvicorn-->>Vite: HTTP 200 + JSON
    Vite-->>Browser: HTTP response
    Browser-->>Client: Response object
    Client->>Client: Check HTTP and JSON fields
    Client-->>React: Typed success or error
    React-->>Browser: Render connected or disconnected
```

## Why `/api/health` is relative

The frontend uses `/api/health`, not a hardcoded backend host, so the browser calls the same origin that served the page. During local development Vite routes that request to the backend. This avoids scattering backend URLs through UI code and helps avoid cross-origin browser requests in the development setup.

The UI currently displays the local backend address as status context, but the request itself uses `/api/health`.

## Explicit market data flow

The market data form sends `POST /api/data/import` only after the user submits a
symbol, asset type, and inclusive date range. Vite removes `/api` and forwards the
request to FastAPI. The route calls the selected `MarketDataProvider`, validates
and normalizes the returned candles, and upserts them into local SQLite. The
frontend then reads the instrument list and selected symbol's stored daily candles
through `GET /api/data/instruments` and `GET /api/data/candles`. Loading the page
or reading those endpoints never triggers a provider request.

See [the market data guide](08-market-data.md) for request and response examples,
validation, persistence, and provider limitations.

## Development proxy versus production

The proxy in `vite.config.ts` is a **development server feature**. It maps `/api/*` to the local FastAPI process and strips the `/api` prefix. It does not configure a production web server, reverse proxy, deployment platform, TLS, authentication, or public hostname. If the app is deployed later, production hosting must explicitly route API requests to the backend. No production hosting is configured now.

## Error behavior

If the backend is stopped, the proxy cannot complete the request and the client reports that it could not reach the API. Non-success HTTP codes become an HTTP error. Invalid JSON or an unexpected status/service pair gets a separate message. The page shows these errors in its disconnected state, and the user can retry. The request signal is aborted if the component unmounts or a new retry replaces it.
