# 2. Frontend explained

[Project overview](01-project-overview.md) · [Backend explained](03-backend-explained.md)

## What the frontend tools do

The **frontend** is the part that runs in the user's browser. **React** builds the page from components: reusable functions that describe what should appear. `App` in `frontend/src/App.tsx` selects the Market Data, Market Scanner, Strategy Lab, and upcoming workspaces inside the shared application shell.

**TypeScript** is JavaScript with static type checking. A type can describe the exact fields expected from an API, so mistakes can be found while building instead of only after opening the page. For example, `HealthResponse` in `frontend/src/api/health.ts` says that `status` is `'ok'` and `service` is `'quant-lab-api'`.

**Vite** serves the frontend during development and bundles it for a production build. It also provides the local `/api` proxy described in [the communication guide](04-frontend-backend-communication.md).

## How the page starts

`frontend/index.html` provides the root HTML element. `frontend/src/main.tsx` imports the CSS and `App`, then mounts the React application into that element with `createRoot`. `StrictMode` enables extra development checks from React; it does not add an application feature. In development, StrictMode may run an effect setup, clean it up, and run it again to expose unsafe side effects. That can start and cancel an extra health request while opening the page; it is not periodic polling.

`frontend/src/index.css` contains global colors, layout, responsive rules, and button styles. CSS controls appearance; it does not perform the API request or determine the health response.

## State and the API status

In `App.tsx`, `ApiState` is a TypeScript union with three possibilities:

```ts
type ApiState =
  | { status: "loading" }
  | { status: "connected" }
  | { status: "disconnected"; message: string };
```

This is **state**: information that can change while the page is open. `useState` stores the current state. React renders different text and styles for each case. The page starts in `loading`, then the request resolves to `connected` or `disconnected`.

The `useEffect` in `App` starts `fetchHealth` when the component loads and when the `attempt` counter changes. A successful response sets the connected state. A failure sets the disconnected state with a readable message. The Retry button first returns the UI to loading and increments `attempt`, which triggers another request. There is no background polling.

The effect creates an `AbortController` and passes its signal to the client. Its cleanup calls `abort()` when React removes the component or replaces the effect. This cancels the old request where possible and the catch handler ignores an aborted request, preventing an obsolete result from changing the screen.

## Why the API client is separate

`frontend/src/api/health.ts` and `frontend/src/api/market-data.ts` keep network details out of the UI. The market data client validates response shapes before returning typed instruments and candles. A component can focus on displaying state rather than repeating fetch and response checks.

Simplified example based on the existing flow:

```ts
fetchHealth(controller.signal)
  .then(() => setApiState({ status: "connected" }))
  .catch((error: unknown) => {
    if (!controller.signal.aborted) {
      setApiState({
        status: "disconnected",
        message: error instanceof Error ? error.message : "Unexpected error",
      });
    }
  });
```

## Dependencies and lockfile

`frontend/package.json` lists direct frontend dependencies and scripts such as `dev`, `lint`, and `build`. `frontend/pnpm-lock.yaml` records the exact resolved dependency graph. Keeping the lockfile makes installs more consistent across machines. Run `pnpm install --frozen-lockfile` from `frontend/` to install without rewriting it.

The UI uses shared Base UI components following shadcn/ui conventions, Tailwind utility styles, and TanStack Query for server state. Market Data imports and displays local daily candles; Market Scanner displays deterministic indicators; Strategy Lab currently exposes an optional manual strategy-definition editor. The intended future Strategy Lab is an agent research supervision workspace. Dataset snapshots and research runs are currently backend API capabilities rather than a full user-facing workflow.

## Adding a component

For a reusable UI element, create a `.tsx` component under `frontend/src/components/`, accept typed **props** (inputs passed from a parent), then import it into the relevant page. Keep API calls in `src/api/` when they are network operations. Pages are lazy-loaded from `App.tsx` and use shared query hooks.
