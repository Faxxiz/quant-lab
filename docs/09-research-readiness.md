# Research Readiness and Agent

## Current scope

Research Readiness provides local, durable records for exact data selections and runs. A deterministic daily-bar backtester evaluates saved long-only strategies against verified snapshots. The local Research Agent now generates and evaluates a bounded set of candidates without manual strategy configuration. It does not execute live trades.

A dataset snapshot records selected instrument IDs, inclusive date range, candle interval and price basis. Its canonical manifest contains instrument/provider metadata, the exact candle values, related import records and quality warnings. The manifest is stored independently from mutable market-data rows. A SHA-256 hash of the canonical manifest is checked when the snapshot is retrieved. Creating another snapshot from unchanged inputs produces the same content hash; changing underlying candles does not alter an already saved snapshot.

Snapshots are stored as a canonical JSON manifest in SQLite. This deliberately duplicates the selected candle values: that copy is what makes a snapshot immutable when imports correct or replace source rows. It avoids introducing an object store or additional dependency. Large universes and high-frequency data may require a more compact content-addressed or columnar snapshot format later.

## Warnings and known data limits

Snapshot warnings include empty selections, limited observed range, missing volume, incomplete candle-to-import lineage, mixed source labels, and the inability to verify trading-session completeness without exchange calendars. Adjusted-price snapshots are marked because an upstream provider can revise historical adjustment factors. The snapshot itself remains unchanged, but a later import can contain different adjusted values and therefore produce a different hash.

The current yfinance adapter provides daily history through one public-data adapter. Current instrument metadata and current symbol mappings are not point-in-time records. The project does not yet have a delisted-instrument universe, historical membership snapshots, exchange calendars, multi-source reconciliation or a completeness guarantee. Snapshotting preserves what was stored; it does not make the source historically complete or remove survivorship bias.

## Research runs

A research run references a dataset snapshot, optional exact strategy ID and revision, JSON configuration, engine version, lifecycle timestamps, status, warnings, validation metadata, and structured results. `POST /research/backtests` verifies the immutable snapshot, resolves the exact strategy revision, runs the engine, and stores results on the existing research-run record. A new backtest request creates a new run; it never replaces another run.

Strategy references are either both present or both absent and are protected by a composite SQLite foreign key. Terminal run states cannot be reopened. Backtests record the engine version and normalized execution configuration, snapshot hash, strategy-definition hash, chart-ready equity and drawdown series, completed trades, and any open position.

Current API routes:

- `POST /research/datasets/snapshots`, `GET /research/datasets/snapshots`, and `GET /research/datasets/snapshots/{snapshot_id}`.
- `POST /research/runs`, `GET /research/runs`, `GET /research/runs/{run_id}`, and `PATCH /research/runs/{run_id}` for valid lifecycle transitions and recorded validation metadata.
- `POST /research/backtests` to run a daily, one-instrument, long-only simulation against an existing snapshot and exact strategy revision.
- `POST /research/agent/cycles` with an optional integer seed (default `17`) to start an asynchronous cycle; `POST /research/agent/cycles/{run_id}/cancel` requests safe cancellation. Read progress, results and history through the research-run routes.

## Autonomous research cycle

The agent chooses the local daily dataset with the most candles among datasets with at least 300 candles. It snapshots at most the latest ten calendar years and generates twelve candidates from supported SMA, EMA, RSI and MACD rules. Candidate definitions use two-condition ALL/ANY entry and exit groups. The recorded seed makes candidate generation repeatable for the same training data. Each candidate gets a new immutable strategy revision and a separate research-run record.

The chronological split is 60% training, 20% selection and 20% final holdout. Training-only prices may set moving-average thresholds. Candidate scoring uses selection return, drawdown, trade sufficiency, two selection subwindows, training-to-selection degradation and a 10 bps fee/slippage stress. Candidates with fewer than ten training or selection trades, a selection drawdown over 50%, or stress return below -25% are rejected. Only the highest ranked survivor advances. The final holdout slice is fetched after this choice is persisted as `selection_frozen`; the existing validation service evaluates that candidate over two holdout windows and fee/slippage scenarios. A candidate is marked validated only when holdout sample and drawdown checks pass. This state is not a profitability claim.

Cycles run in one local background worker, with twelve candidates and a ten-year input bound. Progress and completed candidate experiments are persisted in existing research-run records. Cancellation is checked between candidate operations, so it may wait for a currently running backtest or final validation to finish. A restart does not resume a cycle; startup marks unfinished agent and candidate runs failed with an interruption warning. The API process prevents a second active cycle before accepting a new one.

### Leakage and overfitting limits

The orchestration keeps only training and selection slices in the candidate evaluation path and retrieves the holdout slice after freezing selection. However, all three periods remain in one immutable snapshot in the shared SQLite database. This is a code-level workflow boundary, not a database-enforced permission boundary: other code with snapshot-store access could read holdout candles early. A future phase should provide separate training/selection and sealed holdout stores, or an evaluation service that accepts only a frozen candidate ID and releases holdout results once.

The current agent limits one candidate batch to twelve but does not correct statistically for searching many candidates or for repeated cycles across the same history. It explores parameter variations but does not measure local parameter-neighborhood sensitivity, and profit factor/win rate are recorded rather than used as ranking gates. Two selection windows and one final holdout reduce some selection risk but do not remove overfitting, survivorship bias, or source-data revisions. The user interface labels historical metrics as research evidence, not forecasts. The source universe and current instrument mappings are not point-in-time.

### Persistent agent runtime

The lifecycle API (`GET /agent`, `POST /agent/start`, `/agent/pause`,
`/agent/resume`, and `/agent/stop`) controls a separate local monitoring worker.
It inspects stored market-data coverage and recent research records, records
activity, and sleeps until signalled or its low-frequency idle interval expires.
Market-data imports signal the worker to inspect sooner. This runtime does not
launch research cycles, admit candidates, or create paper sessions.

Agent state, transition history, and worker ownership are stored in SQLite schema
version 6. A database-wide owner record prevents another API process from
starting a competing worker. Clean application shutdown stops the runtime. If a
process crashes while active, the next startup changes the state to `paused` and
records that an explicit resume is required; it never restarts the worker or
creates paper orders implicitly. The status response includes `worker_alive` so
persisted state is not presented as proof that a worker is running.

The engine evaluates conditions after each daily close and fills resulting market orders at the next observed candle open, with configured adverse slippage and fees. It does not synthesize missing sessions, pyramid, reverse, or force-close at the end of the snapshot. Open positions are marked to the final close and remain separate from completed trade metrics. Unadjusted OHLC is the execution-oriented mode; adjusted OHLC simulations are explicitly labelled as research prices. The initial benchmark buys at the first open and values a round-trip liquidation at the final close using the same cost settings. Session completeness remains uncertain without exchange calendars.

## Future Global Intelligence provenance

News and event ingestion is not implemented. Future external information should be immutable and versioned, and research should reference an exact information snapshot or cutoff. At minimum, an event record/version should distinguish:

- `published_at`: the source's original publication time, including timezone and source-reported precision.
- `first_observed_at`: when Quant Lab first retrieved or otherwise knew about that version.
- Source identity and source item ID, with canonical URL or provider reference and retrieval provenance.
- Verification/reliability status with the method, reviewer or source record that assigned it; do not overwrite earlier assessments.
- Event classification, entity/instrument links and classification schema/model version.
- Immutable content/version identity, supersedes/corrects links, and a content hash.

A historical experiment must only include versions whose `first_observed_at` is at or before its information cutoff. Publication time alone is insufficient: content can be backdated, corrected or first discovered later. Store both clocks and use first-observed availability for point-in-time eligibility. The run should retain the exact set/version IDs and cutoff used, so later corrections or classifications cannot leak into a past experiment. This applies to geopolitical events, sanctions, macroeconomic releases, central-bank decisions, earnings, regulation, supply disruptions and other market-relevant events.

## Migration and operation

SQLite schema version 6 persists research-run results, repairs missing snapshot summary columns from integrity-verified manifests, and adds durable autonomous-agent state and worker-ownership tables while preserving existing market-data and research rows. Migrations are transactional and can be retried if an upgrade fails. Tests use temporary databases and provider fixtures only. Back up the local database before upgrades; snapshots increase local database storage in exchange for reproducibility.

## Next research milestone

Add sealed holdout access at the persistence/service boundary, controls for repeated hypothesis testing across cycles, broader data-quality and point-in-time universe handling, and stronger candidate robustness checks. Paper trading remains a separate future phase and must not be inferred from a historical validation result. See the [product roadmap](01-project-overview.md).
