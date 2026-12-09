import threading
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from backend.data.autonomous import run_cycle
from backend.data.backtesting import (
    ENGINE_VERSION,
    BacktestRequest,
    BacktestValidationError,
    run_backtest,
)
from backend.data.eligibility import (
    experiment_eligibility_reason,
    require_experiment_eligible,
)
from backend.data.models import CandleInterval
from backend.data.research import (
    DatasetSnapshot,
    DatasetSnapshotRequest,
    DatasetSnapshotSummary,
    InvalidRunTransition,
    ResearchResourceNotFound,
    ResearchRunCreate,
    ResearchRunRecord,
    ResearchRunStatusUpdate,
    SnapshotInstrumentNotFound,
    SnapshotIntegrityError,
    SQLiteResearchStore,
)
from backend.data.research_validation import ValidationConfiguration, run_validation
from backend.data.storage import SQLiteMarketDataStore
from backend.data.strategies import SQLiteStrategyStore

router = APIRouter(prefix="/research", tags=["research readiness"])


async def get_research_store(request: Request) -> SQLiteResearchStore:
    return request.app.state.research_store


async def get_strategy_store(request: Request) -> SQLiteStrategyStore:
    return request.app.state.strategy_store


async def get_market_store(request: Request) -> SQLiteMarketDataStore:
    return request.app.state.market_data_store


class AgentStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seed: int = Field(default=17, ge=0, le=2**32 - 1)


@router.post("/agent/cycles", response_model=ResearchRunRecord, status_code=202)
async def start_agent_cycle(
    payload: AgentStartRequest,
    request: Request,
    store: Annotated[SQLiteResearchStore, Depends(get_research_store)],
    market: Annotated[SQLiteMarketDataStore, Depends(get_market_store)],
    strategies: Annotated[SQLiteStrategyStore, Depends(get_strategy_store)],
) -> ResearchRunRecord:
    async with request.app.state.agent_async_lock:
        active = [
            run
            for run in store.list_runs(500)
            if run.configuration.get("kind") == "autonomous_agent"
            and run.status in {"created", "queued", "running"}
        ]
        if active:
            raise HTTPException(
                status_code=409, detail="A research cycle is already active"
            )
        eligible = []
        for item in market.get_coverage().datasets:
            if item.interval != CandleInterval.DAILY or item.candle_count < 300:
                continue
            instrument = market.get_instrument(item.instrument_id)
            if instrument and experiment_eligibility_reason(instrument) is None:
                eligible.append(item)
        if not eligible:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Research needs at least 300 daily candles for an instrument "
                    "with stock/ETF, USD, and recognized US exchange metadata."
                ),
            )
        dataset = max(
            eligible, key=lambda item: (item.candle_count, item.instrument_id)
        )
        assert dataset.instrument_id
        last_date = date.fromisoformat(dataset.last_date)
        snapshot_start = max(
            date.fromisoformat(dataset.first_date), last_date - timedelta(days=3650)
        )
        initial_snapshot = store.create_snapshot(
            DatasetSnapshotRequest(
                instrument_ids=[dataset.instrument_id],
                start=snapshot_start,
                end=last_date,
                interval=CandleInterval.DAILY,
                price_basis=dataset.price_basis,
            )
        )
        run = store.create_run(
            ResearchRunCreate(
                snapshot_id=initial_snapshot.snapshot_id,
                configuration={"kind": "autonomous_agent", "seed": payload.seed},
                engine_version=ENGINE_VERSION,
            )
        )
        cancel = threading.Event()
        request.app.state.agent_cancel[run.run_id] = cancel
        request.app.state.agent_executor.submit(
            run_cycle, run.run_id, payload.seed, market, store, strategies, cancel
        )
        return run


@router.post("/agent/cycles/{run_id}/cancel", response_model=ResearchRunRecord)
async def cancel_agent_cycle(
    run_id: int,
    request: Request,
    store: Annotated[SQLiteResearchStore, Depends(get_research_store)],
) -> ResearchRunRecord:
    run = store.get_run(run_id)
    if run is None or run.configuration.get("kind") != "autonomous_agent":
        raise HTTPException(status_code=404, detail="Agent cycle not found")
    if run.status not in {"created", "queued", "running"}:
        raise HTTPException(
            status_code=409, detail="Research cycle is already finished"
        )
    event = request.app.state.agent_cancel.get(run_id)
    if event:
        event.set()
    return run


class ValidationRequest(BacktestRequest):
    validation: ValidationConfiguration


@router.post(
    "/validations",
    response_model=ResearchRunRecord,
    status_code=status.HTTP_201_CREATED,
)
async def create_validation(
    payload: ValidationRequest,
    store: Annotated[SQLiteResearchStore, Depends(get_research_store)],
    strategies: Annotated[SQLiteStrategyStore, Depends(get_strategy_store)],
) -> ResearchRunRecord:
    """Persist a reproducible chronological validation experiment."""
    try:
        snapshot = store.get_snapshot(payload.snapshot_id)
    except SnapshotIntegrityError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Dataset snapshot not found")
    try:
        for instrument in snapshot.manifest.instruments:
            require_experiment_eligible(instrument)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    strategy = strategies.get(payload.strategy_id, payload.strategy_revision)
    if strategy is None:
        raise HTTPException(status_code=404, detail="Strategy revision not found")
    try:
        results = await run_in_threadpool(
            run_validation,
            snapshot,
            strategy.definition,
            payload.configuration,
            payload.validation,
        )
    except (BacktestValidationError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    configuration = {
        "execution": payload.configuration.model_dump(mode="json"),
        "validation": payload.validation.model_dump(mode="json"),
        "snapshot_hash": snapshot.content_hash,
        "strategy_definition_hash": results["training"]["strategy_definition_hash"],
    }
    run = store.create_run(
        ResearchRunCreate(
            snapshot_id=snapshot.snapshot_id,
            strategy_id=payload.strategy_id,
            strategy_revision=payload.strategy_revision,
            configuration=configuration,
            engine_version=ENGINE_VERSION,
        )
    )
    store.update_run(run.run_id, ResearchRunStatusUpdate(status="queued"))
    store.update_run(run.run_id, ResearchRunStatusUpdate(status="running"))
    return store.update_run(
        run.run_id,
        ResearchRunStatusUpdate(
            status="completed",
            engine_version=ENGINE_VERSION,
            validation_results={
                "snapshot_hash": snapshot.content_hash,
                "strategy_revision": payload.strategy_revision,
                "strategy_definition_hash": configuration["strategy_definition_hash"],
                "status": results["aggregate"]["status"],
                "profitability_claim_permitted": False,
            },
            results=results,
        ),
    )  # type: ignore[return-value]


@router.post(
    "/backtests", response_model=ResearchRunRecord, status_code=status.HTTP_201_CREATED
)
async def create_backtest(
    payload: BacktestRequest,
    store: Annotated[SQLiteResearchStore, Depends(get_research_store)],
    strategies: Annotated[SQLiteStrategyStore, Depends(get_strategy_store)],
) -> ResearchRunRecord:
    """Run against verified local snapshot data and an exact saved revision."""
    try:
        snapshot = store.get_snapshot(payload.snapshot_id)
    except SnapshotIntegrityError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Dataset snapshot not found")
    try:
        for instrument in snapshot.manifest.instruments:
            require_experiment_eligible(instrument)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    strategy = strategies.get(payload.strategy_id, payload.strategy_revision)
    if strategy is None:
        raise HTTPException(status_code=404, detail="Strategy revision not found")
    try:
        result = await run_in_threadpool(
            run_backtest, snapshot, strategy.definition, payload.configuration
        )
    except (BacktestValidationError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    normalized = payload.configuration.model_dump(mode="json")
    run = store.create_run(
        ResearchRunCreate(
            snapshot_id=snapshot.snapshot_id,
            strategy_id=payload.strategy_id,
            strategy_revision=payload.strategy_revision,
            configuration={
                "execution": normalized,
                "snapshot_hash": snapshot.content_hash,
                "strategy_definition_hash": result.strategy_definition_hash,
            },
            engine_version=ENGINE_VERSION,
            warnings=result.warnings,
        )
    )
    store.update_run(run.run_id, ResearchRunStatusUpdate(status="queued"))
    store.update_run(run.run_id, ResearchRunStatusUpdate(status="running"))
    return store.update_run(
        run.run_id,
        ResearchRunStatusUpdate(
            status="completed",
            engine_version=ENGINE_VERSION,
            validation_results={
                "snapshot_integrity": "verified",
                "snapshot_hash": snapshot.content_hash,
                "strategy_revision": payload.strategy_revision,
                "strategy_definition_hash": result.strategy_definition_hash,
                "warmup_evaluation_count": result.warmup_evaluation_count,
                "unevaluable_evaluation_count": result.unevaluable_evaluation_count,
            },
            results=result.model_dump(mode="json"),
        ),
    )  # type: ignore[return-value]


@router.post(
    "/datasets/snapshots",
    response_model=DatasetSnapshot,
    status_code=status.HTTP_201_CREATED,
)
async def create_dataset_snapshot(
    payload: DatasetSnapshotRequest,
    store: Annotated[SQLiteResearchStore, Depends(get_research_store)],
) -> DatasetSnapshot:
    try:
        return store.create_snapshot(payload)
    except SnapshotInstrumentNotFound as error:
        raise HTTPException(
            status_code=404,
            detail={
                "message": "Instruments are not stored locally",
                "instrument_ids": error.instrument_ids,
            },
        ) from error
    except (ValueError, SnapshotIntegrityError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/datasets/snapshots", response_model=list[DatasetSnapshotSummary])
async def list_dataset_snapshots(
    store: Annotated[SQLiteResearchStore, Depends(get_research_store)],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[DatasetSnapshotSummary]:
    return store.list_snapshots(limit)


@router.get("/datasets/snapshots/{snapshot_id}", response_model=DatasetSnapshot)
async def get_dataset_snapshot(
    snapshot_id: int,
    store: Annotated[SQLiteResearchStore, Depends(get_research_store)],
) -> DatasetSnapshot:
    try:
        snapshot = store.get_snapshot(snapshot_id)
    except (ValueError, SnapshotIntegrityError) as error:
        raise HTTPException(status_code=500, detail=str(error)) from error
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Dataset snapshot not found")
    return snapshot


@router.post(
    "/runs", response_model=ResearchRunRecord, status_code=status.HTTP_201_CREATED
)
async def create_research_run(
    payload: ResearchRunCreate,
    store: Annotated[SQLiteResearchStore, Depends(get_research_store)],
) -> ResearchRunRecord:
    try:
        return store.create_run(payload)
    except ResearchResourceNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/runs", response_model=list[ResearchRunRecord])
async def list_research_runs(
    store: Annotated[SQLiteResearchStore, Depends(get_research_store)],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[ResearchRunRecord]:
    return store.list_runs(limit)


@router.get("/runs/{run_id}", response_model=ResearchRunRecord)
async def get_research_run(
    run_id: int,
    store: Annotated[SQLiteResearchStore, Depends(get_research_store)],
) -> ResearchRunRecord:
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Research run not found")
    return run


@router.patch("/runs/{run_id}", response_model=ResearchRunRecord)
async def update_research_run(
    run_id: int,
    payload: ResearchRunStatusUpdate,
    store: Annotated[SQLiteResearchStore, Depends(get_research_store)],
) -> ResearchRunRecord:
    try:
        run = store.update_run(run_id, payload)
    except InvalidRunTransition as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    if run is None:
        raise HTTPException(status_code=404, detail="Research run not found")
    return run
