import { useEffect, useState } from 'react'
import { fetchHealth } from './api/health'

type ApiState =
  | { status: 'loading' }
  | { status: 'connected' }
  | { status: 'disconnected'; message: string }

function App() {
  const [apiState, setApiState] = useState<ApiState>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    fetchHealth(controller.signal)
      .then(() => setApiState({ status: 'connected' }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        setApiState({
          status: 'disconnected',
          message:
            error instanceof Error ? error.message : 'An unexpected error occurred.',
        })
      })

    return () => controller.abort()
  }, [attempt])

  const connected = apiState.status === 'connected'

  return (
    <div className="app-shell">
      <header className="site-header">
        <a className="brand" href="/" aria-label="Quant Lab home">
          <span className="brand-mark" aria-hidden="true">Q</span>
          <span>Quant Lab</span>
        </a>
        <span className="header-note">LOCAL WORKSPACE</span>
      </header>

      <main className="main-content">
        <section className="intro" aria-labelledby="page-title">
          <p className="eyebrow">Research environment</p>
          <h1 id="page-title">Your research workspace</h1>
          <p className="lede">Personal quantitative research workspace.</p>
        </section>

        <section className="status-panel" aria-labelledby="api-title">
          <div className="panel-heading">
            <div>
              <p className="eyebrow">System status</p>
              <h2 id="api-title">Backend API</h2>
            </div>
            <span
              className={`status-pill ${apiState.status}`}
              role="status"
              aria-live="polite"
            >
              <span className="status-dot" aria-hidden="true" />
              {apiState.status === 'loading'
                ? 'Checking connection'
                : connected
                  ? 'Connected'
                  : 'Disconnected'}
            </span>
          </div>

          <div className="status-details">
            <p>
              {apiState.status === 'loading'
                ? 'Checking whether the local API is reachable…'
                : connected
                  ? 'The local API is responding and ready.'
                  : apiState.message}
            </p>
            <code>http://127.0.0.1:8000</code>
          </div>

          <div className="panel-footer">
            <span className="connection-note">Local development connection</span>
            <button
              type="button"
              onClick={() => {
                setApiState({ status: 'loading' })
                setAttempt((value) => value + 1)
              }}
              disabled={apiState.status === 'loading'}
            >
              {apiState.status === 'loading' ? 'Checking…' : 'Retry connection'}
            </button>
          </div>
        </section>

        <p className="workspace-note">No broker connection or live order execution.</p>
      </main>

      <footer className="site-footer">Quant Lab <span>·</span> Local research only</footer>
    </div>
  )
}

export default App
