from datetime import date

import pytest
from pydantic import ValidationError

from backend.data.backtesting import BacktestConfiguration
from backend.data.models import Candle, CandleInterval, Instrument, PriceBasis
from backend.data.research import DatasetManifest, DatasetSnapshot
from backend.data.research_validation import ValidationConfiguration, run_validation
from backend.data.strategies import RuleCondition, RuleGroup, StrategyDefinition


def _snapshot() -> DatasetSnapshot:
    candles = [
        Candle(
            instrument_id=1,
            symbol="TEST",
            interval=CandleInterval.DAILY,
            price_basis=PriceBasis.UNADJUSTED,
            session_date=date(2026, 1, i + 1),
            open=10 + i,
            high=12 + i,
            low=9 + i,
            close=11 + i,
            volume=100,
            source="synthetic",
        )
        for i in range(10)
    ]
    return DatasetSnapshot(
        snapshot_id=5,
        created_at="2026-01-01T00:00:00Z",
        content_hash="b" * 64,
        candle_count=len(candles),
        warning_count=0,
        manifest=DatasetManifest(
            instrument_ids=[1],
            start=date(2026, 1, 1),
            end=date(2026, 1, 10),
            interval=CandleInterval.DAILY,
            price_basis=PriceBasis.UNADJUSTED,
            instruments=[
                Instrument(instrument_id=1, symbol="TEST", provider_symbol="TEST")
            ],
            candles=candles,
            imports=[],
            warnings=[],
        ),
    )


def test_walk_forward_uses_successive_chronological_evaluation_windows():
    strategy = StrategyDefinition(
        interval="1d",
        price_basis="unadjusted",
        direction="long",
        entry=RuleGroup(
            logic="all",
            conditions=[
                RuleCondition(value="close", operator="greater_than", threshold=0)
            ],
        ),
        exit=RuleGroup(
            logic="all",
            conditions=[
                RuleCondition(value="close", operator="less_than", threshold=0)
            ],
        ),
    )
    result = run_validation(
        _snapshot(),
        strategy,
        BacktestConfiguration(
            initial_capital=1000,
            sizing_mode="fixed_quantity",
            sizing_value=1,
            fee_bps=0,
            slippage_bps=0,
            quantity_precision=2,
        ),
        ValidationConfiguration(
            training_end=date(2026, 1, 5),
            evaluation_start=date(2026, 1, 6),
            evaluation_end=date(2026, 1, 10),
            walk_forward_windows=2,
        ),
    )
    windows = result["walk_forward_windows"]
    assert [(w["start"], w["end"], w["candle_count"]) for w in windows] == [
        ("2026-01-06", "2026-01-07", 2),
        ("2026-01-08", "2026-01-10", 3),
    ]
    assert result["snapshot_hash"] == "b" * 64
    assert result["aggregate"]["status"] == "insufficient_evidence"
    assert result["aggregate"]["profitability_claim_permitted"] is False
    assert len(windows[0]["cost_scenarios"]) == 3


def test_validation_rejects_overlapping_or_reversed_periods():
    with pytest.raises(ValidationError):
        ValidationConfiguration(
            training_end=date(2026, 1, 7),
            evaluation_start=date(2026, 1, 6),
            evaluation_end=date(2026, 1, 8),
        )
