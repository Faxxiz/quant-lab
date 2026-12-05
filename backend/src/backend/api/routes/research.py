from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from starlette.concurrency import run_in_threadpool

from backend.data.backtesting import (
    ENGINE_VERSION,
    BacktestRequest,
    BacktestValidationError,
    run_backtest,
)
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
from backend.data.strategies import SQLiteStrategyStore

router = APIRouter(prefix="/research", tags=["research readiness"])


async def get_research_store(request: Request) -> SQLiteResearchStore:
    return request.app.state.research_store


async def get_strategy_store(request: Request) -> SQLiteStrategyStore:
    return request.app.state.strategy_store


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
