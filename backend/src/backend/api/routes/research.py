from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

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

router = APIRouter(prefix="/research", tags=["research readiness"])


async def get_research_store(request: Request) -> SQLiteResearchStore:
    return request.app.state.research_store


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
