import asyncio
import json
import sqlite3
from datetime import UTC, date, datetime

import httpx
import pytest
from pydantic import ValidationError

from backend.api.routes.research import get_research_store
from backend.data.models import Candle, CandleInterval, Instrument, PriceBasis
from backend.data.research import (
    DatasetSnapshotRequest,
    InvalidRunTransition,
    ResearchResourceNotFound,
    ResearchRunCreate,
    ResearchRunStatus,
    ResearchRunStatusUpdate,
    SnapshotInstrumentNotFound,
    SnapshotIntegrityError,
    SQLiteResearchStore,
)
from backend.data.storage import SQLiteMarketDataStore
from backend.data.strategies import SQLiteStrategyStore, StrategyInput
from backend.main import app


def candle(
    symbol: str,
    day: int,
    close: float,
    *,
    instrument_id: int,
    basis: PriceBasis = PriceBasis.ADJUSTED,
    volume: float | None = 10,
) -> Candle:
    return Candle(
        instrument_id=instrument_id,
        symbol=symbol,
        interval=CandleInterval.DAILY,
        price_basis=basis,
        session_date=date(2026, 1, day),
        open=close - 1,
        high=close + 1,
        low=close - 2,
        close=close,
        volume=volume,
        source="fixture-provider",
    )


def request(instrument_ids: list[int], **overrides) -> DatasetSnapshotRequest:
    return DatasetSnapshotRequest(
        instrument_ids=instrument_ids,
        start="2026-01-01",
        end="2026-01-05",
        interval="1d",
        price_basis="adjusted",
        **overrides,
    )


@pytest.fixture
def stores(tmp_path):
    path = tmp_path / "research.sqlite"
    market = SQLiteMarketDataStore(path)
    research = SQLiteResearchStore(path)
    strategies = SQLiteStrategyStore(path)
    return path, market, research, strategies


def test_snapshot_selects_exact_instruments_dates_interval_and_basis(stores):
    _, market, research, _ = stores
    one = market.save_instrument(Instrument(symbol="ONE", provider_symbol="ONE"))
    two = market.save_instrument(Instrument(symbol="TWO", provider_symbol="TWO"))
    market.save_candles(
        [
            candle("ONE", 1, 10, instrument_id=one),
            candle("ONE", 3, 12, instrument_id=one),
            candle("ONE", 3, 20, instrument_id=one, basis=PriceBasis.UNADJUSTED),
            candle("TWO", 3, 22, instrument_id=two),
            Candle(
                instrument_id=one,
                symbol="ONE",
                interval=CandleInterval.MINUTE_1,
                timestamp_utc=datetime(2026, 1, 3, 15, 0, tzinfo=UTC),
                open=11,
                high=13,
                low=10,
                close=12,
                volume=5,
                source="fixture-provider",
                price_basis=PriceBasis.ADJUSTED,
            ),
        ]
    )

    snapshot = research.create_snapshot(request([one]))

    assert snapshot.candle_count == 2
    assert snapshot.manifest.instrument_ids == [one]
    assert [item.session_date for item in snapshot.manifest.candles] == [
        date(2026, 1, 1),
        date(2026, 1, 3),
    ]
    assert all(
        item.price_basis == PriceBasis.ADJUSTED for item in snapshot.manifest.candles
    )
    assert snapshot.manifest.warnings


def test_snapshot_is_immutable_after_candle_correction_and_hash_is_deterministic(
    stores,
):
    _, market, research, _ = stores
    instrument_id = market.save_instrument(
        Instrument(symbol="IMM", provider_symbol="IMM")
    )
    original = candle("IMM", 2, 10, instrument_id=instrument_id)
    market.save_candles([original])
    selection = request([instrument_id])

    first = research.create_snapshot(selection)
    repeated = research.create_snapshot(selection)
    market.save_import(
        Instrument(instrument_id=instrument_id, symbol="IMM", provider_symbol="IMM"),
        [original.model_copy(update={"close": 11, "high": 12})],
        requested_start=date(2026, 1, 1),
        requested_end=date(2026, 1, 5),
        source="fixture-provider",
        price_basis=PriceBasis.ADJUSTED,
        imported_at=datetime(2026, 1, 6, tzinfo=UTC),
    )
    changed_snapshot = research.create_snapshot(selection)

    assert first.content_hash == repeated.content_hash
    assert first.manifest.candles[0].close == 10
    assert research.get_snapshot(first.snapshot_id).manifest.candles[0].close == 10
    assert changed_snapshot.content_hash != first.content_hash
    assert changed_snapshot.manifest.candles[0].close == 11


def test_snapshot_warns_for_empty_incomplete_and_missing_volume_data(stores):
    _, market, research, _ = stores
    empty_id = market.save_instrument(
        Instrument(symbol="EMPTY", provider_symbol="EMPTY")
    )
    partial_id = market.save_instrument(
        Instrument(symbol="PART", provider_symbol="PART")
    )
    market.save_candles([candle("PART", 3, 12, instrument_id=partial_id, volume=None)])

    snapshot = research.create_snapshot(request([empty_id, partial_id]))
    codes = {
        (warning.code, warning.instrument_id) for warning in snapshot.manifest.warnings
    }

    assert ("no_candles", empty_id) in codes
    assert ("observed_range_shorter_than_requested", partial_id) in codes
    assert ("missing_volume", partial_id) in codes
    assert ("session_completeness_unverified", None) in codes


def test_snapshot_unknown_instrument_rolls_back_without_creating_record(stores):
    _, _, research, _ = stores
    with pytest.raises(SnapshotInstrumentNotFound):
        research.create_snapshot(request([9876]))
    assert research.list_snapshots() == []


def test_snapshot_content_hash_detects_stored_manifest_corruption(stores):
    path, market, research, _ = stores
    instrument_id = market.save_instrument(
        Instrument(symbol="HASH", provider_symbol="HASH")
    )
    market.save_candles([candle("HASH", 2, 10, instrument_id=instrument_id)])
    snapshot = research.create_snapshot(request([instrument_id]))
    with sqlite3.connect(path) as db:
        db.execute(
            "UPDATE dataset_snapshots SET manifest_json=? WHERE snapshot_id=?",
            (json.dumps({"tampered": True}), snapshot.snapshot_id),
        )
    with pytest.raises(SnapshotIntegrityError):
        research.get_snapshot(snapshot.snapshot_id)


def test_snapshot_captures_import_lineage_and_provider_parameters(stores):
    _, market, research, _ = stores
    instrument = Instrument(symbol="PROV", provider_symbol="PROV", exchange="XNAS")
    imported_candle = candle("PROV", 2, 10, instrument_id=1)
    record = market.save_import(
        instrument,
        [imported_candle],
        requested_start=date(2026, 1, 1),
        requested_end=date(2026, 1, 5),
        source="fixture-provider",
        price_basis=PriceBasis.ADJUSTED,
        imported_at=datetime(2026, 1, 6, tzinfo=UTC),
        provider_parameters={"interval": "1d", "auto_adjust": True},
    )

    snapshot = research.create_snapshot(request([record.instrument_id]))

    assert snapshot.manifest.candles[0].created_import_id == record.import_id
    assert len(snapshot.manifest.imports) == 1
    assert snapshot.manifest.imports[0].provider_parameters == {
        "interval": "1d",
        "auto_adjust": True,
    }
    assert snapshot.manifest.instruments[0].provider_symbol == "PROV"


def test_research_run_lifecycle_persists_snapshot_strategy_revision_and_results(stores):
    _, market, research, strategy_store = stores
    instrument_id = market.save_instrument(
        Instrument(symbol="RUN", provider_symbol="RUN")
    )
    market.save_candles([candle("RUN", 2, 10, instrument_id=instrument_id)])
    snapshot = research.create_snapshot(request([instrument_id]))
    group = {
        "logic": "all",
        "conditions": [{"value": "close", "operator": "greater_than", "threshold": 1}],
    }
    definition = {
        "definition_schema_version": 1,
        "interval": "1d",
        "price_basis": "adjusted",
        "direction": "long",
        "entry": group,
        "exit": group,
    }
    strategy = strategy_store.create(
        StrategyInput(name="Candidate", definition=definition)
    )

    run = research.create_run(
        ResearchRunCreate(
            snapshot_id=snapshot.snapshot_id,
            strategy_id=strategy.strategy_id,
            strategy_revision=strategy.current_revision,
            configuration={"protocol": "daily-bars", "seed": 7},
        )
    )
    assert run.status == ResearchRunStatus.CREATED
    queued = research.update_run(run.run_id, ResearchRunStatusUpdate(status="queued"))
    running = research.update_run(run.run_id, ResearchRunStatusUpdate(status="running"))
    completed = research.update_run(
        run.run_id,
        ResearchRunStatusUpdate(
            status="completed",
            engine_version="future-engine-1",
            warnings=["evaluation not implemented in Sprint 14"],
            validation_results={"data_gate": "passed"},
        ),
    )

    assert queued.started_at is None
    assert running.started_at is not None
    assert completed.completed_at is not None
    assert completed.configuration == {"protocol": "daily-bars", "seed": 7}
    assert completed.strategy_revision == 1
    assert completed.validation_results == {"data_gate": "passed"}
    assert research.get_run(run.run_id) == completed
    assert research.list_runs() == [completed]
    with pytest.raises(InvalidRunTransition):
        research.update_run(run.run_id, ResearchRunStatusUpdate(status="running"))


def test_research_run_requires_strategy_pair_and_existing_references(stores):
    _, _, research, _ = stores
    with pytest.raises(ValidationError):
        ResearchRunCreate(snapshot_id=1, strategy_id=2, configuration={})
    with pytest.raises(ResearchResourceNotFound, match="not found"):
        research.create_run(ResearchRunCreate(snapshot_id=999))
    with pytest.raises(ValueError, match="finite JSON"):
        ResearchRunCreate(
            snapshot_id=1, configuration={"not_finite": float("inf")}
        ).validate_json()


def test_schema_v3_migration_and_rollback_preserve_existing_rows(stores):
    path, market, _, _ = stores
    instrument_id = market.save_instrument(
        Instrument(symbol="MIG", provider_symbol="MIG")
    )
    market.save_candles([candle("MIG", 2, 10, instrument_id=instrument_id)])
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA user_version=2")
        db.execute("DROP TABLE research_runs")
        db.execute("DROP TABLE dataset_snapshots")
        db.execute("CREATE TABLE dataset_snapshots (incompatible TEXT)")
    with pytest.raises(sqlite3.OperationalError, match="already exists"):
        SQLiteMarketDataStore(path)
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM candles").fetchone()[0] == 1
        db.execute("DROP TABLE dataset_snapshots")
    migrated = SQLiteMarketDataStore(path)
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 3
    assert migrated.get_candles(instrument_id, CandleInterval.DAILY)[0].close == 10


def test_snapshot_and_run_http_endpoints(stores):
    _, market, research, _ = stores
    instrument_id = market.save_instrument(
        Instrument(symbol="HTTP", provider_symbol="HTTP")
    )
    market.save_candles([candle("HTTP", 2, 10, instrument_id=instrument_id)])

    async def override():
        return research

    app.dependency_overrides[get_research_store] = override
    try:

        async def exercise():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                created = await client.post(
                    "/research/datasets/snapshots",
                    json={
                        "instrument_ids": [instrument_id],
                        "start": "2026-01-01",
                        "end": "2026-01-05",
                        "interval": "1d",
                        "price_basis": "adjusted",
                    },
                )
                assert created.status_code == 201
                snapshot_id = created.json()["snapshot_id"]
                run_response = await client.post(
                    "/research/runs", json={"snapshot_id": snapshot_id}
                )
                assert run_response.status_code == 201
                run_id = run_response.json()["run_id"]
                updated = await client.patch(
                    f"/research/runs/{run_id}", json={"status": "queued"}
                )
                assert (
                    updated.status_code == 200 and updated.json()["status"] == "queued"
                )
                assert (await client.get(f"/research/runs/{run_id}")).status_code == 200
                assert (
                    await client.get("/research/datasets/snapshots?limit=10")
                ).status_code == 200

        asyncio.run(exercise())
    finally:
        app.dependency_overrides.clear()
