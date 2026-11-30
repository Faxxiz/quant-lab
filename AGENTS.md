# Quant Lab agent instructions

Quant Lab is a personal quantitative research and algorithmic trading laboratory. Build it in small phases: a local foundation first, then data and research tooling, then strategy research. Do not skip ahead into execution.

- Keep the frontend and backend independent, with a clear HTTP API boundary.
- Use TypeScript for the frontend and Python 3.12+ for the backend.
- Prefer small, maintainable changes, and add tests for behavior that can break.
- Do not introduce paid APIs, cloud services, or subscriptions without explicit approval.
- No real-money trading, leverage, or live order execution during development.
- Never let an LLM make financial calculations or execute trades. Calculations and any future order logic belong in tested project code.
- In future research code, avoid look-ahead bias, data leakage, survivorship bias, and overfitting.
