from concurrent.futures import ThreadPoolExecutor
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.api.routes.paper_trading import start_session
from backend.data.models import Candle, CandleInterval, PriceBasis
from backend.data.paper_trading import PaperSessionCreate, PaperTradingStore
from backend.data.strategies import (
    RuleCondition,
    RuleGroup,
    StrategyDefinition,
)


def candles():
    return [
        Candle(
            instrument_id=1,
            symbol="TEST",
            interval=CandleInterval.DAILY,
            price_basis=PriceBasis.UNADJUSTED,
            session_date=date(2026, 1, 1),
            open=10,
            high=12,
            low=9,
            close=11,
            source="synthetic",
        ),
        Candle(
            instrument_id=1,
            symbol="TEST",
            interval=CandleInterval.DAILY,
            price_basis=PriceBasis.UNADJUSTED,
            session_date=date(2026, 1, 2),
            open=12,
            high=13,
            low=11,
            close=12,
            source="synthetic",
        ),
    ]


def definition():
    return StrategyDefinition(
        price_basis="unadjusted",
        direction="long",
        entry=RuleGroup(
            logic="all",
            conditions=[
                RuleCondition(value="close", operator="greater_than", threshold=10)
            ],
        ),
        exit=RuleGroup(
            logic="all",
            conditions=[
                RuleCondition(value="close", operator="less_than", threshold=5)
            ],
        ),
    )


def test_paper_fill_next_open_fees_and_duplicate_candle_once(tmp_path):
    store = PaperTradingStore(tmp_path / "paper.sqlite")
    candidate = {"candidate_id": "candidate-1", "lifecycle": "validated"}
    session = store.create(
        PaperSessionCreate(
            research_run_id=1,
            candidate_id="candidate-1",
            initial_capital=1000,
            fee_bps=100,
            slippage_bps=100,
            max_allocation=0.95,
            max_exposure=0.95,
        ),
        candidate,
        definition(),
        1,
        PriceBasis.UNADJUSTED,
        "USD",
        2,
        1,
        date(2026, 1, 1),
    )
    store.process(session["session_id"], candles(), definition())
    # A fresh store instance models application restart recovery.
    store = PaperTradingStore(tmp_path / "paper.sqlite")
    store.process(session["session_id"], candles(), definition())
    current = store.get(session["session_id"])
    assert current["last_date"] == "2026-01-02"
    assert current["quantity"] > 0
    assert current["cash"] >= 0
    assert current["fees"] > 0 and current["slippage"] > 0
    fills = [event for event in current["events"] if event["event_type"] == "fill_buy"]
    processed = [
        event
        for event in current["events"]
        if event["event_type"] == "candle_processed"
    ]
    assert len(fills) == 1
    assert len(processed) == 1
    assert current["equity"] == current["cash"] + current["quantity"] * 12
    buy = fills[0]["payload"]
    assert buy["quantity"] * buy["price"] + buy["fee"] <= 950


def test_pause_resume_stop_are_explicit(tmp_path):
    store = PaperTradingStore(tmp_path / "paper.sqlite")
    session = store.create(
        PaperSessionCreate(
            research_run_id=1,
            candidate_id="candidate-1",
            initial_capital=1000,
            fee_bps=5,
            slippage_bps=5,
            max_allocation=0.95,
            max_exposure=0.95,
        ),
        {"candidate_id": "candidate-1"},
        definition(),
        1,
        PriceBasis.UNADJUSTED,
        "USD",
        2,
        1,
        date(2026, 1, 1),
    )
    assert store.transition(session["session_id"], "pause")["status"] == "paused"
    assert store.transition(session["session_id"], "resume")["status"] == "active"
    assert store.transition(session["session_id"], "stop")["status"] == "stopped"


def test_concurrent_processors_commit_a_candle_once(tmp_path):
    path = tmp_path / "paper.sqlite"
    store = PaperTradingStore(path)
    session = store.create(
        PaperSessionCreate(
            research_run_id=1,
            candidate_id="candidate-1",
            initial_capital=1000,
            fee_bps=5,
            slippage_bps=5,
            max_allocation=0.95,
            max_exposure=0.95,
        ),
        {"candidate_id": "candidate-1"},
        definition(),
        1,
        PriceBasis.UNADJUSTED,
        "USD",
        2,
        1,
        date(2026, 1, 1),
    )
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                PaperTradingStore(path).process,
                session["session_id"],
                candles(),
                definition(),
            )
            for _ in range(2)
        ]
        for future in futures:
            future.result()
    current = PaperTradingStore(path).get(session["session_id"])
    assert len([e for e in current["events"] if e["event_type"] == "fill_buy"]) == 1
    assert len(current["equity_curve"]) == 1


def test_corrupt_session_requires_explicit_stop_not_silent_resume(tmp_path):
    store = PaperTradingStore(tmp_path / "paper.sqlite")
    session = store.create(
        PaperSessionCreate(
            research_run_id=1,
            candidate_id="candidate-1",
            initial_capital=1000,
            fee_bps=5,
            slippage_bps=5,
            max_allocation=0.95,
            max_exposure=0.95,
        ),
        {"candidate_id": "candidate-1"},
        definition(),
        1,
        PriceBasis.UNADJUSTED,
        "USD",
        2,
        1,
        date(2026, 1, 1),
    )
    store.mark_error(session["session_id"], "test reconciliation failure")
    assert store.get(session["session_id"])["status"] == "error"
    try:
        store.transition(session["session_id"], "resume")
    except ValueError as error:
        assert "Cannot resume" in str(error)
    else:
        raise AssertionError("Errored session unexpectedly resumed")


def test_session_admission_rejects_candidate_without_validation():
    run = SimpleNamespace(
        configuration={"kind": "autonomous_agent"},
        status=SimpleNamespace(value="completed"),
        results={
            "candidates": [{"candidate_id": "candidate-1", "lifecycle": "rejected"}]
        },
        snapshot_id=3,
    )
    research = SimpleNamespace(get_run=lambda _: run)
    payload = PaperSessionCreate(
        research_run_id=1,
        candidate_id="candidate-1",
        initial_capital=1000,
        fee_bps=5,
        slippage_bps=5,
        max_allocation=0.95,
        max_exposure=0.95,
    )
    with pytest.raises(HTTPException) as error:
        import asyncio

        asyncio.run(
            start_session(
                payload,
                None,
                None,
                research,
                None,
                None,
            )
        )
    assert error.value.status_code == 422
    assert "failed validation" in error.value.detail


@pytest.mark.parametrize(
    "asset_type,exchange,currency,price_basis,admitted",
    [
        ("stock", "NYQ", "USD", PriceBasis.UNADJUSTED, True),
        ("crypto", "CCC", "USD", PriceBasis.UNADJUSTED, False),
        ("stock", None, "USD", PriceBasis.UNADJUSTED, False),
        ("etf", "LSE", "GBP", PriceBasis.UNADJUSTED, False),
        ("stock", "NYQ", "USD", PriceBasis.ADJUSTED, False),
    ],
)
def test_session_admission_checks_universe_and_freezes_revision(
    tmp_path, asset_type, exchange, currency, price_basis, admitted
):
    strategy_definition = definition()
    candidate = {
        "candidate_id": "candidate-1",
        "lifecycle": "validated",
        "holdout_status": "sufficient_evidence",
        "strategy_id": 2,
        "strategy_revision": 1,
        "parameter_configuration": strategy_definition.model_dump(mode="json"),
    }
    run = SimpleNamespace(
        configuration={"kind": "autonomous_agent"},
        status=SimpleNamespace(value="completed"),
        results={"candidates": [candidate]},
        snapshot_id=3,
    )
    snapshot = SimpleNamespace(
        manifest=SimpleNamespace(
            interval=CandleInterval.DAILY,
            instrument_ids=[1],
            price_basis=price_basis,
        )
    )
    record = SimpleNamespace(definition=strategy_definition)
    captured = {}

    class FakeSessionStore:
        def create(self, *args):
            captured["args"] = args
            return {"session_id": "paper-1"}

    async def invoke():
        return await start_session(
            PaperSessionCreate(
                research_run_id=1,
                candidate_id="candidate-1",
                initial_capital=1000,
                fee_bps=5,
                slippage_bps=5,
                max_allocation=0.95,
                max_exposure=0.95,
            ),
            None,
            FakeSessionStore(),
            SimpleNamespace(get_run=lambda _: run, get_snapshot=lambda _: snapshot),
            SimpleNamespace(get=lambda *_: record),
            SimpleNamespace(
                get_instrument=lambda _: SimpleNamespace(
                    symbol="TEST",
                    asset_type=asset_type,
                    exchange=exchange,
                    currency=currency,
                ),
                get_candles=lambda *_args, **_kwargs: candles(),
            ),
        )

    import asyncio

    if admitted:
        assert asyncio.run(invoke()) == {"session_id": "paper-1"}
        assert captured["args"][2] == strategy_definition
        assert captured["args"][6:8] == (2, 1)
    else:
        expected = (
            "unadjusted-price" if price_basis == PriceBasis.ADJUSTED else "not eligible"
        )
        with pytest.raises(HTTPException, match=expected):
            asyncio.run(invoke())
        assert "args" not in captured
