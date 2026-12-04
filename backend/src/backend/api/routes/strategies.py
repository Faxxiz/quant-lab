from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status

from backend.data.strategies import (
    RevisionConflict,
    RevisionSummary,
    SQLiteStrategyStore,
    StrategyInput,
    StrategyRecord,
)

router = APIRouter(prefix="/strategies", tags=["strategies"])


async def get_strategy_store(request: Request) -> SQLiteStrategyStore:
    return request.app.state.strategy_store


@router.get("", response_model=list[StrategyRecord])
async def list_strategies(
    store: Annotated[SQLiteStrategyStore, Depends(get_strategy_store)],
) -> list[StrategyRecord]:
    return store.list()


@router.post("", response_model=StrategyRecord, status_code=status.HTTP_201_CREATED)
async def create_strategy(
    payload: StrategyInput,
    store: Annotated[SQLiteStrategyStore, Depends(get_strategy_store)],
) -> StrategyRecord:
    return store.create(payload)


@router.get("/{strategy_id}", response_model=StrategyRecord)
async def get_strategy(
    strategy_id: int,
    store: Annotated[SQLiteStrategyStore, Depends(get_strategy_store)],
) -> StrategyRecord:
    record = store.get(strategy_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Strategy not found")
    return record


@router.put("/{strategy_id}", response_model=StrategyRecord)
async def update_strategy(
    strategy_id: int,
    payload: StrategyInput,
    store: Annotated[SQLiteStrategyStore, Depends(get_strategy_store)],
    expected_revision: Annotated[int, Header(alias="If-Match", ge=1)],
) -> StrategyRecord:
    try:
        record = store.update(strategy_id, expected_revision, payload)
    except RevisionConflict as error:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Strategy revision changed",
                "current_revision": error.current_revision,
            },
        ) from error
    if record is None:
        raise HTTPException(status_code=404, detail="Strategy not found")
    return record


@router.get("/{strategy_id}/revisions", response_model=list[RevisionSummary])
async def list_revisions(
    strategy_id: int,
    store: Annotated[SQLiteStrategyStore, Depends(get_strategy_store)],
) -> list[RevisionSummary]:
    revisions = store.revisions(strategy_id)
    if revisions is None:
        raise HTTPException(status_code=404, detail="Strategy not found")
    return revisions


@router.get("/{strategy_id}/revisions/{revision}", response_model=StrategyRecord)
async def get_revision(
    strategy_id: int,
    revision: int,
    store: Annotated[SQLiteStrategyStore, Depends(get_strategy_store)],
) -> StrategyRecord:
    record = store.get(strategy_id, revision)
    if record is None:
        raise HTTPException(status_code=404, detail="Strategy revision not found")
    return record


@router.delete("/{strategy_id}", response_model=StrategyRecord)
async def archive_strategy(
    strategy_id: int,
    store: Annotated[SQLiteStrategyStore, Depends(get_strategy_store)],
) -> StrategyRecord:
    record = store.archive(strategy_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Strategy not found")
    return record
