"""Bounded, deterministic local research-cycle orchestration."""

from __future__ import annotations

import hashlib
import random
import threading
from datetime import date
from typing import Any

from backend.data.backtesting import ENGINE_VERSION, BacktestConfiguration, run_backtest
from backend.data.eligibility import experiment_eligibility_reason
from backend.data.models import CandleInterval, PriceBasis
from backend.data.research import (
    DatasetSnapshot,
    ResearchRunCreate,
    ResearchRunStatus,
    ResearchRunStatusUpdate,
    SQLiteResearchStore,
)
from backend.data.research_validation import ValidationConfiguration, run_validation
from backend.data.storage import SQLiteMarketDataStore
from backend.data.strategies import (
    RuleCondition,
    RuleGroup,
    RuleLogic,
    RuleOperator,
    RuleValue,
    SQLiteStrategyStore,
    StrategyDefinition,
    StrategyDirection,
    StrategyInput,
)


class ResearchCancelled(Exception):
    pass


def generate_candidates(
    seed: int, count: int, price_basis: PriceBasis, price_reference: float
) -> list[dict[str, Any]]:
    """Generate bounded supported-rule definitions with stable deduplication."""
    rng = random.Random(seed)
    templates = [
        (RuleValue.SMA, RuleOperator.CROSSES_ABOVE),
        (RuleValue.EMA, RuleOperator.CROSSES_ABOVE),
        (RuleValue.RSI, RuleOperator.LESS_THAN),
        (RuleValue.MACD, RuleOperator.CROSSES_ABOVE),
        (RuleValue.MACD_HISTOGRAM, RuleOperator.CROSSES_ABOVE),
    ]
    values: list[dict[str, Any]] = []
    seen: set[str] = set()
    attempts = 0
    while len(values) < count and attempts < count * 30:
        attempts += 1
        value, operator = templates[rng.randrange(len(templates))]
        threshold = 0
        period = rng.choice([8, 12, 14, 20, 26, 30])
        if value in {RuleValue.SMA, RuleValue.EMA}:
            threshold = price_reference * rng.choice([0.98, 1.0, 1.02])
        if value in {RuleValue.MACD, RuleValue.MACD_HISTOGRAM}:
            parameters = {"fast_period": 8, "slow_period": 21, "signal_period": 5}
        else:
            parameters = {"period": period} if value != RuleValue.CLOSE else {}
        if value == RuleValue.RSI:
            threshold = rng.choice([25, 30, 35, 40])
        condition = RuleCondition(
            value=value, operator=operator, threshold=threshold, parameters=parameters
        )
        second_value = rng.choice([RuleValue.RSI, RuleValue.MACD_HISTOGRAM])
        if second_value == RuleValue.RSI:
            second_condition = RuleCondition(
                value=second_value,
                operator=RuleOperator.LESS_THAN,
                threshold=rng.choice([30, 35, 40]),
                parameters={"period": rng.choice([8, 14, 20])},
            )
        else:
            second_condition = RuleCondition(
                value=second_value,
                operator=RuleOperator.CROSSES_ABOVE,
                threshold=0,
                parameters={"fast_period": 8, "slow_period": 21, "signal_period": 5},
            )
        exit_value = RuleValue.RSI
        exit_period = 14
        exit_condition = RuleCondition(
            value=exit_value,
            operator=RuleOperator.GREATER_THAN,
            threshold=65,
            parameters={"period": exit_period},
        )
        exit_cross = RuleCondition(
            value=RuleValue.MACD_HISTOGRAM,
            operator=RuleOperator.CROSSES_BELOW,
            threshold=0,
            parameters={"fast_period": 8, "slow_period": 21, "signal_period": 5},
        )
        entry_logic = rng.choice([RuleLogic.ALL, RuleLogic.ANY])
        exit_logic = rng.choice([RuleLogic.ALL, RuleLogic.ANY])
        definition = StrategyDefinition(
            price_basis=price_basis,
            direction=StrategyDirection.LONG,
            entry=RuleGroup(
                logic=entry_logic,
                conditions=[condition, second_condition],
            ),
            exit=RuleGroup(logic=exit_logic, conditions=[exit_condition, exit_cross]),
        )
        canonical = definition.model_dump_json()
        fingerprint = hashlib.sha256(canonical.encode()).hexdigest()
        if fingerprint not in seen:
            seen.add(fingerprint)
            values.append(
                {
                    "definition": definition,
                    "fingerprint": fingerprint,
                    "hypothesis": (
                        f"Test {entry_logic.value.upper()} entry behavior using "
                        f"{value.value.upper()} and {second_value.value.upper()}, "
                        f"and {exit_logic.value.upper()} exits using RSI and MACD."
                    ),
                }
            )
    return values


def _period(snapshot: DatasetSnapshot, candles: list) -> DatasetSnapshot:
    start = candles[0].session_date
    end = candles[-1].session_date
    assert start is not None and end is not None
    return snapshot.model_copy(
        update={
            "candle_count": len(candles),
            "manifest": snapshot.manifest.model_copy(
                update={"candles": candles, "start": start, "end": end}
            ),
        }
    )


def _metrics(result: Any) -> dict[str, Any]:
    return {
        "percentage_return": result.percentage_return,
        "maximum_drawdown": result.maximum_drawdown,
        "completed_trade_count": result.completed_trade_count,
        "profit_factor": result.profit_factor,
        "win_rate": result.win_rate,
        "fees_paid": result.fees_paid,
        "estimated_slippage_cost": result.estimated_slippage_cost,
        "warnings": result.warnings,
    }


def run_cycle(
    run_id: int,
    seed: int,
    market: SQLiteMarketDataStore,
    research: SQLiteResearchStore,
    strategies: SQLiteStrategyStore,
    cancel: threading.Event,
) -> None:
    """Run chronological train/selection/holdout stages; holdout follows freeze."""
    parent = research.get_run(run_id)
    if parent is None:
        return
    progress: dict[str, Any] = {
        "phase": "starting",
        "seed": seed,
        "candidates": [],
        "selected_candidate": None,
    }
    active_experiment_id: int | None = None

    def save(phase: str) -> None:
        progress["phase"] = phase
        current = research.get_run(run_id)
        if current and current.status == ResearchRunStatus.RUNNING:
            research.update_run(
                run_id, ResearchRunStatusUpdate(status="running", results=progress)
            )

    try:
        research.update_run(run_id, ResearchRunStatusUpdate(status="queued"))
        research.update_run(
            run_id, ResearchRunStatusUpdate(status="running", results=progress)
        )
        available = []
        for dataset in market.get_coverage().datasets:
            if dataset.interval != CandleInterval.DAILY or dataset.candle_count < 300:
                continue
            instrument = market.get_instrument(dataset.instrument_id)
            if instrument and experiment_eligibility_reason(instrument) is None:
                available.append(dataset)
        if not available:
            raise ValueError(
                "Research needs at least 300 daily candles for an instrument with "
                "stock/ETF, USD, and recognized US exchange metadata."
            )
        dataset = max(
            available, key=lambda item: (item.candle_count, item.instrument_id)
        )
        assert dataset.instrument_id
        snapshot = research.get_snapshot(parent.snapshot_id)
        if snapshot is None:
            raise ValueError("The research cycle snapshot is unavailable.")
        candles = sorted(
            snapshot.manifest.candles,
            key=lambda candle: candle.session_date or date.min,
        )
        n = len(candles)
        train_end, selection_end = n * 60 // 100, n * 80 // 100
        training = _period(snapshot, candles[:train_end])
        selection = _period(snapshot, candles[train_end:selection_end])
        price_basis = snapshot.manifest.price_basis
        progress.update(
            {
                "snapshot_id": snapshot.snapshot_id,
                "snapshot_hash": snapshot.content_hash,
                "instrument_id": dataset.instrument_id,
                "instrument_currency": dataset.currency,
                "boundaries": {
                    "training": [
                        str(candles[0].session_date),
                        str(candles[train_end - 1].session_date),
                    ],
                    "selection": [
                        str(candles[train_end].session_date),
                        str(candles[selection_end - 1].session_date),
                    ],
                    "holdout": [
                        str(candles[selection_end].session_date),
                        str(candles[-1].session_date),
                    ],
                },
                "data_warnings": [
                    warning.message for warning in snapshot.manifest.warnings
                ],
            }
        )
        price_reference = sum(c.close for c in training.manifest.candles) / len(
            training.manifest.candles
        )
        snapshot_id = snapshot.snapshot_id
        snapshot_hash = snapshot.content_hash
        del snapshot, candles
        save("generating")
        candidates = generate_candidates(seed, 12, price_basis, price_reference)
        scored: list[tuple[float, dict[str, Any]]] = []
        for index, candidate in enumerate(candidates, 1):
            if cancel.is_set():
                raise ResearchCancelled
            definition = candidate["definition"]
            strategy = strategies.create(
                StrategyInput(
                    name=f"Agent {run_id} candidate {index}",
                    description=candidate["hypothesis"],
                    definition=definition,
                )
            )
            exp = research.create_run(
                ResearchRunCreate(
                    snapshot_id=snapshot_id,
                    strategy_id=strategy.strategy_id,
                    strategy_revision=strategy.current_revision,
                    configuration={
                        "agent_cycle_id": run_id,
                        "stage": "training_and_selection",
                        "seed": seed,
                        "snapshot_hash": snapshot_hash,
                    },
                    engine_version=ENGINE_VERSION,
                )
            )
            active_experiment_id = exp.run_id
            research.update_run(exp.run_id, ResearchRunStatusUpdate(status="queued"))
            research.update_run(exp.run_id, ResearchRunStatusUpdate(status="running"))
            if cancel.is_set():
                raise ResearchCancelled
            execution = BacktestConfiguration(
                initial_capital=10_000,
                sizing_mode="equity_fraction",
                sizing_value=0.95,
                fee_bps=5,
                slippage_bps=5,
                quantity_precision=6,
            )
            train_result = run_backtest(training, definition, execution)
            selected_result = run_backtest(selection, definition, execution)
            selection_candles = selection.manifest.candles
            split = len(selection_candles) // 2
            selection_windows = [
                run_backtest(
                    _period(selection, selection_candles[:split]),
                    definition,
                    execution,
                ),
                run_backtest(
                    _period(selection, selection_candles[split:]),
                    definition,
                    execution,
                ),
            ]
            stress = run_backtest(
                selection,
                definition,
                execution.model_copy(update={"fee_bps": 10.0, "slippage_bps": 10.0}),
            )
            reasons = []
            if (
                train_result.completed_trade_count < 10
                or selected_result.completed_trade_count < 10
            ):
                reasons.append(
                    "Fewer than 10 completed trades in training or selection data"
                )
            if selected_result.maximum_drawdown < -0.5:
                reasons.append("Selection drawdown exceeded 50%")
            if stress.percentage_return < -0.25:
                reasons.append(
                    "Selection performance failed 10 bps fee and slippage stress"
                )
            # Penalize drawdown and cost fragility; return alone is insufficient.
            degradation = (
                train_result.percentage_return - selected_result.percentage_return
            )
            score = (
                selected_result.percentage_return
                + selected_result.maximum_drawdown
                + min(stress.percentage_return, selected_result.percentage_return)
                + min(window.percentage_return for window in selection_windows)
                - max(0, degradation)
            )
            item = {
                "candidate_id": f"{run_id}-{candidate['fingerprint'][:16]}",
                "strategy_id": strategy.strategy_id,
                "strategy_revision": strategy.current_revision,
                "hypothesis": candidate["hypothesis"],
                "generation": {"method": "seeded_supported_rule_grid_v1", "seed": seed},
                "parameter_configuration": definition.model_dump(mode="json"),
                "dataset_requirements": {
                    "interval": "1d",
                    "price_basis": price_basis.value,
                },
                "training": _metrics(train_result),
                "selection": _metrics(selected_result),
                "selection_windows": [_metrics(window) for window in selection_windows],
                "training_to_selection_degradation": degradation,
                "fee_slippage_stress": _metrics(stress),
                "score": score,
                "lifecycle": "rejected" if reasons else "selected_for_validation",
                "rejection_reasons": reasons,
                "experiment_run_id": None,
            }
            research.update_run(
                exp.run_id,
                ResearchRunStatusUpdate(
                    status="completed",
                    results={
                        "training": item["training"],
                        "selection": item["selection"],
                        "selection_windows": item["selection_windows"],
                        "stress": item["fee_slippage_stress"],
                    },
                ),
            )
            active_experiment_id = None
            item["experiment_run_id"] = exp.run_id
            progress["candidates"].append(item)
            if not reasons:
                scored.append((score, item))
            save(f"evaluating {index}/{len(candidates)}")
        if cancel.is_set():
            raise ResearchCancelled
        if not scored:
            progress["ranked_candidates"] = []
            finish = ResearchRunStatusUpdate(
                status="completed",
                results={**progress, "phase": "completed_no_candidates_advanced"},
            )
            research.update_run(run_id, finish)
            return
        scored.sort(key=lambda pair: (pair[0], pair[1]["candidate_id"]), reverse=True)
        selected = scored[0][1]
        # Freeze the selection before opening the final holdout snapshot slice.
        selected["lifecycle"] = "selected_for_validation"
        for _, candidate in scored[1:]:
            candidate["lifecycle"] = "rejected"
            candidate["rejection_reasons"].append(
                "Not advanced: ranked below the single-candidate holdout limit"
            )
        progress["selected_candidate"] = selected["candidate_id"]
        progress["ranked_candidates"] = [item["candidate_id"] for _, item in scored]
        save("selection_frozen")
        if cancel.is_set():
            raise ResearchCancelled
        revision = strategies.get(
            selected["strategy_id"], selected["strategy_revision"]
        )
        assert revision
        frozen_snapshot = research.get_snapshot(parent.snapshot_id)
        if frozen_snapshot is None:
            raise ValueError("The frozen dataset snapshot is unavailable.")
        all_candles = sorted(
            frozen_snapshot.manifest.candles,
            key=lambda candle: candle.session_date or date.min,
        )
        holdout = _period(frozen_snapshot, all_candles[selection_end:])
        execution = BacktestConfiguration(
            initial_capital=10_000,
            sizing_mode="equity_fraction",
            sizing_value=0.95,
            fee_bps=5,
            slippage_bps=5,
            quantity_precision=6,
        )
        holdout_result = run_backtest(
            holdout,
            revision.definition,
            execution,
        )
        validation = run_validation(
            frozen_snapshot,
            revision.definition,
            execution,
            ValidationConfiguration(
                training_end=all_candles[selection_end - 1].session_date,
                evaluation_start=all_candles[selection_end].session_date,
                evaluation_end=all_candles[-1].session_date,
                walk_forward_windows=2,
                candidate_count=12,
                parameter_variation_count=6,
                minimum_evaluation_candles=30,
                minimum_completed_trades=10,
                cost_scenarios=[(5.0, 5.0), (10.0, 10.0)],
            ),
        )
        del frozen_snapshot, all_candles
        selected["holdout"] = _metrics(holdout_result)
        selected["holdout_validation"] = {
            "aggregate": validation["aggregate"],
            "walk_forward_windows": validation["walk_forward_windows"],
        }
        holdout_sample_sufficient = validation["aggregate"]["sufficient_sample"]
        holdout_risk_passed = (
            validation["aggregate"]["maximum_evaluation_drawdown"] >= -0.5
        )
        selected["holdout_status"] = (
            "sufficient_evidence"
            if holdout_sample_sufficient and holdout_risk_passed
            else "failed_drawdown_check"
            if holdout_sample_sufficient
            else "insufficient_evidence"
        )
        if holdout_sample_sufficient and holdout_risk_passed:
            selected["lifecycle"] = "validated"
        progress["holdout_accessed_after_selection_freeze"] = True
        research.update_run(
            run_id,
            ResearchRunStatusUpdate(
                status="completed",
                results={**progress, "phase": "completed"},
                validation_results={
                    "snapshot_hash": snapshot_hash,
                    "holdout_access_rule": (
                        "Only the top candidate is evaluated after "
                        "selection is frozen; "
                        "holdout is excluded from generation, tuning, and ranking."
                    ),
                    "profitability_claim_permitted": False,
                },
            ),
        )
    except ResearchCancelled:
        if active_experiment_id is not None:
            research.update_run(
                active_experiment_id,
                ResearchRunStatusUpdate(
                    status="cancelled", warnings=["Parent cycle cancelled."]
                ),
            )
        current = research.get_run(run_id)
        if current and current.status == ResearchRunStatus.RUNNING:
            research.update_run(
                run_id,
                ResearchRunStatusUpdate(
                    status="cancelled", results={**progress, "phase": "cancelled"}
                ),
            )
    except Exception as error:
        if active_experiment_id is not None:
            experiment = research.get_run(active_experiment_id)
            if experiment and experiment.status in {
                ResearchRunStatus.QUEUED,
                ResearchRunStatus.RUNNING,
            }:
                research.update_run(
                    active_experiment_id,
                    ResearchRunStatusUpdate(status="failed", warnings=[str(error)]),
                )
        current = research.get_run(run_id)
        if current and current.status in {
            ResearchRunStatus.QUEUED,
            ResearchRunStatus.RUNNING,
        }:
            research.update_run(
                run_id,
                ResearchRunStatusUpdate(
                    status="failed",
                    warnings=[str(error)],
                    results={**progress, "phase": "failed", "error": str(error)},
                ),
            )
