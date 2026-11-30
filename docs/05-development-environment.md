# 5. Development environment

[Back to README](../README.md) · [Git and GitHub](06-git-and-github.md)

## What runs where

The browser runs the frontend, while two local development servers provide the frontend files and API:

- Vite serves the React application, normally at `http://localhost:5173`.
- Uvicorn serves FastAPI at `http://127.0.0.1:8000`.

Keep them in separate terminals. The API status checks only work while both are running. See [communication details](04-frontend-backend-communication.md).

## Platform and tools

- **Windows and WSL2:** WSL2 lets Windows users run a Linux environment. It is an optional setup choice, not an application dependency.
- **Ubuntu:** a Linux distribution commonly used inside WSL2. Commands in this repository use a Bash-compatible terminal; PowerShell users may choose to run them through WSL.
- **Python:** the backend language. The project requires Python 3.12 or newer, as declared in `backend/pyproject.toml`.
- **uv:** Python project and environment manager. The project uses uv to manage its Python environment: `uv sync` resolves the declared project and lockfile into a virtual environment, and `uv run` runs a command in that environment.
- **Virtual environment:** an isolated set of Python packages for this repository, normally `backend/.venv`. This prevents project dependencies from being mixed into the system Python or another project.
- **Node.js:** JavaScript runtime used by Vite and its tooling. The resolved Vite version requires Node 20.19+, 22.12+, or a later supported line. Check `frontend/pnpm-lock.yaml` when upgrading major tooling.
- **npm and pnpm:** package managers for JavaScript projects. npm is commonly distributed with Node; this repository uses pnpm and commits `frontend/pnpm-lock.yaml`.
- **Cursor:** optional code editor. It does not run the backend or change the project requirements.
- **Codex:** optional coding assistant. It does not replace tests or review of generated changes.
- **Git:** version control for tracking source and documentation edits. GitHub hosting is not required for local development.

The tool list above describes project requirements and optional choices; it does not assert that each tool is installed on every developer's machine.

## Install dependencies

From the repository root:

```bash
cd backend
uv sync
cd ../frontend
pnpm install --frozen-lockfile
```

Run `uv sync` with Python 3.12+. Use Node 20.19+, 22.12+, or later and pnpm for the frontend. `--frozen-lockfile` asks pnpm to use the committed versions without editing the lockfile.

## Run the servers

Terminal 1, backend:

```bash
cd backend
uv run uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Terminal 2, frontend:

```bash
cd frontend
pnpm dev
```

Open the local URL printed by Vite. `--reload` restarts Uvicorn when backend source files change. The backend binds to loopback so it is reachable on the local machine.

## Useful checks

From `backend/`:

```bash
uv run pytest                 # run backend tests
uv run ruff check .           # report lint issues
uv run ruff format --check .  # check formatting without changing files
```

From `frontend/`:

```bash
pnpm lint    # run ESLint
pnpm build   # type-check, then create the Vite production bundle
```

The frontend has no automated test command yet. A build is not a substitute for behavioral tests.

## Troubleshooting

- **`uv` selects an older Python:** install Python 3.12+ and make it available to uv, then run `uv sync` again from `backend/`.
- **`uv sync` cannot reach a package index:** dependency installation needs access to package registries. This project does not use a paid API, but its dependencies still need to be available locally or downloadable.
- **Frontend says disconnected:** make sure Uvicorn is running at `127.0.0.1:8000`, and that Vite was started from `frontend/`. Reload or press Retry connection.
- **Port already in use:** another process may already be using 8000 or 5173. Stop that process or deliberately configure another port and update the proxy target if the backend port changes.
- **`pnpm` is not found:** install/enable pnpm for your Node setup, then run commands from `frontend/`.
- **Build or lint reports errors:** read the file and line reported by the tool; avoid suppressing checks without understanding the cause.
