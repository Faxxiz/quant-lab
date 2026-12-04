# Research Readiness

## Current scope

Research Readiness provides local, durable records for exact data selections and runs. A deterministic daily-bar backtester now evaluates saved long-only strategies against verified snapshots. It does not generate hypotheses or execute live trades.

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

SQLite schema version 5 persists research-run results and repairs missing snapshot summary columns from integrity-verified manifests while preserving market-data and research rows. Migrations are transactional and can be retried if an upgrade fails. Tests use temporary databases and provider fixtures only. Back up the local database before upgrades; snapshots increase local database storage in exchange for reproducibility.

## Next research milestone

Before automated strategy exploration, add chronological holdout and walk-forward validation, robustness checks, and controls for repeated hypothesis testing. Only then should a bounded agent research loop choose candidates for evaluation. See the [product roadmap](01-project-overview.md).
