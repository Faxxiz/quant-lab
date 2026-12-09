# 1. Project overview

[Back to the README](../README.md) · Next: [Frontend explained](02-frontend-explained.md)

## Product direction

Quant Lab is intended to become a local-first, agent-led quantitative research system. The agent should generate and test research hypotheses, validate candidate strategies and explain its evidence. The user supervises the research universe, constraints, uncertainty and authorization of consequential actions; they should not need to write trading rules or choose indicators.

The workspace now includes bounded deterministic candidate research, a backtest engine, walk-forward validation, and local simulated paper sessions. These are research tools, not claims about profitability. There is no broker connection or live execution. Deterministic project code owns numerical calculations, validation gates, and simulation logic; no LLM makes financial calculations or executes trades.

## Current architecture

```mermaid
flowchart LR
    Browser[React and TypeScript workspace] -->|HTTP API| API[FastAPI]
    API --> Market[Market data and SQLite]
    API --> Strategy[Versioned strategy definitions]
    API --> Research[Immutable dataset snapshots and research run records]
    Research --> Engine[Deterministic evaluation and backtesting]
    Engine --> Agent[Bounded deterministic research orchestration]
    Agent -. later .-> Intelligence[Versioned external information]
    Agent --> Paper[Local paper trading and data monitoring]
    Paper -. separately authorized future capability .-> Execution[Controlled execution boundary]
```

The solid lines represent current application components. Dashed components are planned; they are not implemented. See the [Research Readiness guide](09-research-readiness.md) for snapshot guarantees and data limitations.

## Existing functionality

- Local React, TypeScript, FastAPI and SQLite applications with a clear HTTP boundary.
- Explicit daily historical imports through the current yfinance adapter, instrument identity and provider mappings, price bases, import provenance, candle browsing and Dataset Coverage checks.
- Market Scanner calculations for SMA, EMA, RSI and MACD using stored daily closes.
- Strategy Lab API and manual editor for saving typed, versioned strategy definitions.
- Research APIs for immutable dataset snapshots, deterministic backtests, walk-forward validation, and bounded autonomous candidate evaluation.
- Paper trading with an append-only local event ledger, duplicate-candle protection, explicit pause/resume/stop controls, and scheduled daily data updates for active sessions.
- An initial experiment metadata gate for stock/ETF, USD, and recognized US exchanges. It does not independently verify listings because instrument metadata is currently user supplied.

## Internal research infrastructure

- Deterministic indicator, backtest, validation, and ledger calculations with documented conventions and tests.
- Validated strategy definition schemas and immutable revisions.
- SQLite migration/versioning, source lineage and local dataset snapshot payloads with content hashes.
- Research run records that hold exact snapshot and strategy revision references, lifecycle status, results, and validation evidence.

## Planned autonomous capabilities

- Broader and more suitable historical data, point-in-time instrument universes, and explicit data quality gates.
- Stronger out-of-sample isolation, point-in-time instrument universes, and controls for repeated testing and overfitting.
- Bounded AI-assisted hypothesis generation and research orchestration, with project code authoritative for every calculation and gate.
- Global Intelligence that stores versioned, time-aware external information for research without leaking future knowledge.
- Paper trading and monitoring before any separately approved live execution work.

## System boundaries

- **Frontend:** supervision and inspection UI. Strategy Lab's current manual editor is optional advanced tooling, not the intended primary workflow.
- **Market data:** provider adapters, normalized candles, instrument identities, import history and quality checks.
- **Strategy definitions:** typed, serializable candidate definitions, independent of particular instruments.
- **Research records:** immutable data snapshots and durable experiment/run metadata.
- **Future quantitative engine:** deterministic feature calculations, simulation, risk checks and evaluation.
- **Future AI assistance:** propose constrained research candidates and summarize evidence; never calculate metrics or enforce risk.
- **Future Global Intelligence:** external source/event ingestion with original publication time, first-observed time, source identity, verification status and immutable versions.
- **Future execution:** a separate, tightly controlled subsystem requiring explicit authorization and deterministic limits.

Local-first storage is appropriate for the current single-user research workflow. Data-source permissions, data accuracy, historical adjusted-price revisions and missing point-in-time universe data remain constraints; see the [market data guide](08-market-data.md).
