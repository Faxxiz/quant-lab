"""Deterministic chronological validation for saved strategy revisions."""

from __future__ import annotations

from datetime import date
from math import isfinite

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.data.backtesting import (
    ENGINE_VERSION,
    BacktestConfiguration,
    BacktestResults,
    BacktestValidationError,
    run_backtest,
)
from backend.data.research import DatasetSnapshot
from backend.data.strategies import StrategyDefinition


class ValidationConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    training_end: date
    evaluation_start: date
    evaluation_end: date
    walk_forward_windows: int = Field(default=1, ge=1, le=20)
    candidate_count: int = Field(default=1, ge=1)
    parameter_variation_count: int = Field(default=1, ge=1)
    minimum_evaluation_candles: int = Field(default=30, ge=30)
    minimum_completed_trades: int = Field(default=10, ge=10)
    cost_scenarios: list[tuple[float, float]] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_bounds(self) -> ValidationConfiguration:
        if self.training_end >= self.evaluation_start:
            raise ValueError("training_end must be before evaluation_start")
        if self.evaluation_end < self.evaluation_start:
            raise ValueError("evaluation_end must be on or after evaluation_start")
        if not self.cost_scenarios:
            self.cost_scenarios = [(0.0, 0.0), (5.0, 5.0), (10.0, 10.0)]
        if len(self.cost_scenarios) > 20:
            raise ValueError("at most 20 cost scenarios are allowed")
        for fee, slippage in self.cost_scenarios:
            if (
                not isfinite(fee)
                or fee < 0
                or not isfinite(slippage)
                or not 0 <= slippage < 10_000
            ):
                raise ValueError("cost scenarios require finite non-negative bps")
        return self


def _period(
    snapshot: DatasetSnapshot, candles: list, start: date, end: date
) -> DatasetSnapshot:
    selected = [c for c in candles if start <= (c.session_date or date.min) <= end]
    if not selected:
        raise BacktestValidationError(
            f"No candles in requested period {start} through {end}"
        )
    return snapshot.model_copy(
        update={
            "candle_count": len(selected),
            "manifest": snapshot.manifest.model_copy(
                update={"candles": selected, "start": start, "end": end}
            ),
        }
    )


def run_validation(
    snapshot: DatasetSnapshot,
    strategy: StrategyDefinition,
    execution: BacktestConfiguration,
    validation: ValidationConfiguration,
) -> dict:
    """Run exploratory training and untouched chronological evaluation windows.

    The saved strategy is fixed before this call; evaluation outputs never select
    or mutate a candidate. Window metrics are explicitly descriptive evidence.
    """
    candles = sorted(
        snapshot.manifest.candles, key=lambda candle: candle.session_date or date.min
    )
    if (
        validation.training_end > snapshot.manifest.end
        or validation.evaluation_start < snapshot.manifest.start
        or validation.evaluation_end > snapshot.manifest.end
    ):
        raise BacktestValidationError(
            "Training and evaluation boundaries must fit within snapshot boundaries"
        )
    training = _period(
        snapshot, candles, snapshot.manifest.start, validation.training_end
    )
    evaluation_candles = [
        c
        for c in candles
        if validation.evaluation_start
        <= (c.session_date or date.min)
        <= validation.evaluation_end
    ]
    if not evaluation_candles:
        raise BacktestValidationError("No candles in evaluation period")
    if validation.training_end < snapshot.manifest.start:
        raise BacktestValidationError("Training period is outside snapshot boundaries")
    count = min(validation.walk_forward_windows, len(evaluation_candles))
    chunks = [
        evaluation_candles[
            len(evaluation_candles) * i // count : len(evaluation_candles)
            * (i + 1)
            // count
        ]
        for i in range(count)
    ]
    windows = []
    for index, chunk in enumerate(chunks):
        window_start, window_end = chunk[0].session_date, chunk[-1].session_date
        assert window_start is not None and window_end is not None
        period = _period(snapshot, chunk, window_start, window_end)
        base = run_backtest(period, strategy, execution)
        scenarios = []
        for fee, slippage in validation.cost_scenarios:
            scenario = run_backtest(
                period,
                strategy,
                execution.model_copy(update={"fee_bps": fee, "slippage_bps": slippage}),
            )
            scenarios.append(
                {
                    "fee_bps": fee,
                    "slippage_bps": slippage,
                    "percentage_return": scenario.percentage_return,
                    "completed_trade_count": scenario.completed_trade_count,
                    "final_equity": scenario.final_equity,
                }
            )
        windows.append(
            {
                "window": index + 1,
                "start": window_start.isoformat(),
                "end": window_end.isoformat(),
                "candle_count": len(chunk),
                "base": base.model_dump(mode="json"),
                "cost_scenarios": scenarios,
                "sufficient_sample": len(chunk) >= validation.minimum_evaluation_candles
                and base.completed_trade_count >= validation.minimum_completed_trades,
            }
        )
    train_result: BacktestResults = run_backtest(training, strategy, execution)
    sufficient = all(window["sufficient_sample"] for window in windows)
    return {
        "engine_version": ENGINE_VERSION,
        "snapshot_id": snapshot.snapshot_id,
        "snapshot_hash": snapshot.content_hash,
        "dataset_boundaries": {
            "snapshot_start": snapshot.manifest.start.isoformat(),
            "snapshot_end": snapshot.manifest.end.isoformat(),
            "training_start": snapshot.manifest.start.isoformat(),
            "training_end": validation.training_end.isoformat(),
            "evaluation_start": validation.evaluation_start.isoformat(),
            "evaluation_end": validation.evaluation_end.isoformat(),
        },
        "training": train_result.model_dump(mode="json"),
        "walk_forward_windows": windows,
        "aggregate": {
            "window_count": len(windows),
            "mean_evaluation_return": sum(
                w["base"]["percentage_return"] for w in windows
            )
            / len(windows),
            "minimum_evaluation_return": min(
                w["base"]["percentage_return"] for w in windows
            ),
            "maximum_evaluation_drawdown": min(
                w["base"]["maximum_drawdown"] for w in windows
            ),
            "sufficient_sample": sufficient,
            "status": "validated" if sufficient else "insufficient_evidence",
            "profitability_claim_permitted": False,
        },
        "overfitting_awareness": {
            "candidate_count": validation.candidate_count,
            "parameter_variation_count": validation.parameter_variation_count,
            "exploratory_results": True,
            "selection_rule": (
                "Candidate is fixed before evaluation; evaluation results "
                "do not select candidates."
            ),
        },
    }
