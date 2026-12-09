import threading
from datetime import date, timedelta
from types import SimpleNamespace

import backend.data.autonomous as autonomous
from backend.data.autonomous import generate_candidates
from backend.data.models import (
    AssetType,
    Candle,
    CandleInterval,
    Instrument,
    PriceBasis,
)
from backend.data.research import (
    DatasetSnapshotRequest,
    ResearchRunCreate,
    ResearchRunStatus,
    SQLiteResearchStore,
)
from backend.data.storage import SQLiteMarketDataStore
from backend.data.strategies import SQLiteStrategyStore


def test_candidate_generation_is_reproducible_and_deduplicated():
    first = generate_candidates(1234, 12, PriceBasis.ADJUSTED, 100)
    repeated = generate_candidates(1234, 12, PriceBasis.ADJUSTED, 100)
    fingerprints = [item["fingerprint"] for item in first]

    assert fingerprints == [item["fingerprint"] for item in repeated]
    assert len(fingerprints) == len(set(fingerprints))
    assert len(first) == 12
    assert all(item["definition"].direction.value == "long" for item in first)
    assert {item["definition"].entry.logic.value for item in first} == {"all", "any"}
    assert {item["definition"].exit.logic.value for item in first} == {"all", "any"}


def test_candidate_generation_respects_bounded_count():
    assert len(generate_candidates(1, 3, PriceBasis.UNADJUSTED, 50)) == 3


def test_cycle_persists_experiments_and_opens_holdout_after_freeze(
    tmp_path, monkeypatch
):
    path = tmp_path / "agent.sqlite"
    market = SQLiteMarketDataStore(path)
    research = SQLiteResearchStore(path)
    strategies = SQLiteStrategyStore(path)
    instrument_id = market.save_instrument(
        Instrument(
            symbol="SYN",
            provider_symbol="SYN",
            exchange="NYQ",
            currency="USD",
        )
    )
    first = date(2020, 1, 1)
    candles = []
    for index in range(320):
        close = 100 + index * 0.03 + (index % 17) * 0.2
        candles.append(
            Candle(
                instrument_id=instrument_id,
                symbol="SYN",
                interval=CandleInterval.DAILY,
                session_date=first + timedelta(days=index),
                open=close,
                high=close + 1,
                low=close - 1,
                close=close,
                source="synthetic",
                price_basis=PriceBasis.ADJUSTED,
            )
        )
    market.save_candles(candles)
    unsupported_id = market.save_instrument(
        Instrument(
            symbol="COIN",
            provider_symbol="COIN",
            asset_type=AssetType.CRYPTO,
            currency="USD",
        )
    )
    market.save_candles(
        [
            Candle(
                instrument_id=unsupported_id,
                symbol="COIN",
                interval=CandleInterval.DAILY,
                session_date=first + timedelta(days=index),
                open=200 + index * 0.1,
                high=201 + index * 0.1,
                low=199 + index * 0.1,
                close=200 + index * 0.1,
                source="synthetic",
                price_basis=PriceBasis.ADJUSTED,
            )
            for index in range(330)
        ]
    )
    snapshot = research.create_snapshot(
        DatasetSnapshotRequest(
            instrument_ids=[instrument_id],
            start=first,
            end=first + timedelta(days=319),
            interval=CandleInterval.DAILY,
            price_basis=PriceBasis.ADJUSTED,
        )
    )
    cycle = research.create_run(
        ResearchRunCreate(
            snapshot_id=snapshot.snapshot_id,
            configuration={"kind": "autonomous_agent", "seed": 42},
        )
    )

    def fake_backtest(period, _definition, _execution):
        return SimpleNamespace(
            percentage_return=0.05,
            maximum_drawdown=-0.1,
            completed_trade_count=20,
            profit_factor=1.2,
            win_rate=0.55,
            fees_paid=10,
            estimated_slippage_cost=5,
            warnings=[],
        )

    def fake_validation(*_args, **_kwargs):
        assert research.get_run(cycle.run_id).results["phase"] == "selection_frozen"
        return {
            "aggregate": {
                "sufficient_sample": True,
                "maximum_evaluation_drawdown": -0.1,
            },
            "walk_forward_windows": [],
        }

    monkeypatch.setattr(autonomous, "run_backtest", fake_backtest)
    monkeypatch.setattr(autonomous, "run_validation", fake_validation)
    autonomous.run_cycle(
        cycle.run_id, 42, market, research, strategies, threading.Event()
    )

    completed = research.get_run(cycle.run_id)
    assert completed.status == ResearchRunStatus.COMPLETED
    assert completed.results["instrument_id"] == instrument_id
    assert completed.results["holdout_accessed_after_selection_freeze"] is True
    assert completed.results["selected_candidate"]
    experiments = [
        run
        for run in research.list_runs(100)
        if run.configuration.get("agent_cycle_id") == cycle.run_id
    ]
    assert len(experiments) == 12
    assert all(run.status == ResearchRunStatus.COMPLETED for run in experiments)
