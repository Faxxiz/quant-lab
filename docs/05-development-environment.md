# 5. Development environment

[Back to README](../README.md) · [Git and GitHub](06-git-and-github.md)

## What runs where

The browser runs the frontend, while two local development servers provide the frontend files and API:

- Vite serves the React application, normally at `http://localhost:5173`.
- Uvicorn serves FastAPI at `http://127.0.0.1:8000`.

Start both from the repository root with `pnpm dev`. The small root-only
`concurrently` dependency labels both log streams and cleans up child processes
on Ctrl+C; this avoids maintaining a custom process and signal-management script.
It also stops the sibling process if either service exits. See
[communication details](04-frontend-backend-communication.md).

## Platform and tools

- **Windows and WSL2:** WSL2 lets Windows users run a Linux environment. It is an optional setup choice, not an application dependency.
- **Ubuntu:** a Linux distribution commonly used inside WSL2. Commands in this repository use a Bash-compatible terminal; PowerShell users may choose to run them through WSL.
- **Python:** the backend language. The project requires Python 3.12 or newer, as declared in `backend/pyproject.toml`.
- **uv:** Python project and environment manager. The project uses uv to manage its Python environment: `uv sync` resolves the declared project and lockfile into a virtual environment, and `uv run` runs a command in that environment.
- **Virtual environment:** an isolated set of Python packages for this repository, normally `backend/.venv`. This prevents project dependencies from being mixed into the system Python or another project.
- **Node.js:** JavaScript runtime used by Vite and its tooling. The resolved Vite version requires Node 20.19+, 22.12+, or a later supported line. Check `frontend/pnpm-lock.yaml` when upgrading major tooling.
- **npm and pnpm:** package managers for JavaScript projects. npm is commonly distributed with Node; this repository uses pnpm with a root lockfile for the process runner and a separate frontend lockfile for its app dependencies.
- **Cursor:** optional code editor. It does not run the backend or change the project requirements.
- **Codex:** optional coding assistant. It does not replace tests or review of generated changes.
- **Git:** version control for tracking source and documentation edits. GitHub hosting is not required for local development.

The tool list above describes project requirements and optional choices; it does not assert that each tool is installed on every developer's machine.

## Initial setup

Install the root process runner, then sync the two existing applications from the
repository root:

```bash
pnpm install --frozen-lockfile
cd backend && uv sync --locked
cd ../frontend && pnpm install --frozen-lockfile
```

Use Python 3.12+ with `uv`, and Node.js 20.19+ (or 22.12+) with pnpm. The
frontend install uses `--frozen-lockfile` so it does not change the committed
frontend lockfile. `uv sync --locked` installs the backend dependencies without
changing `backend/uv.lock`.

## Start the full application

From the repository root, run:

```bash
pnpm dev
```

The command starts Uvicorn with the existing `backend.main:app` entry point and
the existing Vite `dev` script. Both labeled log streams remain visible in the
same terminal. Press Ctrl+C to stop both servers. If either process exits, the
runner stops the other process as well.

The frontend is normally available at `http://localhost:5173`. FastAPI is at
`http://127.0.0.1:8000`; check `http://127.0.0.1:8000/health` to see its health
response. Vite proxies browser `/api/*` requests to the backend.

To run one application by itself, the existing commands still work. From
`backend/`:

```bash
uv run uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

From `frontend/`:

```bash
pnpm dev
```

Open the local URL printed by Vite. `--reload` restarts Uvicorn when backend source files change. The backend binds to loopback so it is reachable on the local machine.

## Useful checks

From the repository root, run backend tests and Ruff checks with:

```bash
cd backend
uv run pytest                 # run backend tests
uv run ruff check .           # report lint issues
uv run ruff format --check .  # check formatting without changing files
```

Run frontend lint and the production build with:

```bash
cd frontend
pnpm lint    # run ESLint
pnpm build   # type-check, then create the Vite production bundle
```

Frontend behavior is covered by Vitest and React Testing Library; run `pnpm --dir frontend test`. The production build also runs TypeScript project checks. Repository-wide validation is `pnpm check`.

## Import and inspect market data

Start the application with `pnpm dev`, then use **Daily market history** in the
frontend to submit a symbol and inclusive date range. The form explicitly calls
`POST /data/import`; opening the app does not import data. Stored instruments and
candles are read through `GET /data/instruments` and `GET /data/candles`.

The default SQLite file is `data/market_data.sqlite` under the repository root.
Set `QUANT_LAB_DATABASE_PATH` before starting the backend to use another local
file. See the [market data guide](08-market-data.md) for request and response
examples and provider restrictions.

## Troubleshooting

- **`uv` selects an older Python:** install Python 3.12+ and make it available to uv, then run `uv sync` again from `backend/`.
- **`uv sync` cannot reach a package index:** dependency installation needs access to package registries. This project does not use a paid API, but its dependencies still need to be available locally or downloadable.
- **Frontend says disconnected:** make sure `pnpm dev` is running from the project root, or start both services individually with the commands above. Reload or press Retry connection.
- **Port already in use:** another process may already be using 8000 or 5173. Stop that process or deliberately configure another port and update the proxy target if the backend port changes.
- **`pnpm` is not found:** install/enable pnpm for your Node setup, then run the combined command from the project root or the frontend command from `frontend/`.
- **Build or lint reports errors:** read the file and line reported by the tool; avoid suppressing checks without understanding the cause.
