from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.data.eligibility import require_experiment_eligible
from backend.data.models import CandleInterval
from backend.data.paper_trading import PaperSessionCreate, PaperTradingStore
from backend.data.research import SQLiteResearchStore
from backend.data.storage import SQLiteMarketDataStore
from backend.data.strategies import SQLiteStrategyStore

router = APIRouter(prefix="/paper-trading", tags=["paper trading"])


async def get_store(request: Request) -> PaperTradingStore:
    return request.app.state.paper_trading_store


async def get_research(request: Request) -> SQLiteResearchStore:
    return request.app.state.research_store


async def get_strategies(request: Request) -> SQLiteStrategyStore:
    return request.app.state.strategy_store


async def get_market(request: Request) -> SQLiteMarketDataStore:
    return request.app.state.market_data_store


@router.get("/sessions")
async def list_sessions(store: Annotated[PaperTradingStore, Depends(get_store)]):
    return store.list()


@router.get("/market-data-status")
async def market_data_status(request: Request):
    return request.app.state.market_data_scheduler.status()


@router.post("/sessions", status_code=201)
async def start_session(
    payload: PaperSessionCreate,
    request: Request,
    store: Annotated[PaperTradingStore, Depends(get_store)],
    research: Annotated[SQLiteResearchStore, Depends(get_research)],
    strategies: Annotated[SQLiteStrategyStore, Depends(get_strategies)],
    market: Annotated[SQLiteMarketDataStore, Depends(get_market)],
):
    run = research.get_run(payload.research_run_id)
    if (
        run is None
        or run.configuration.get("kind") != "autonomous_agent"
        or run.status.value != "completed"
    ):
        raise HTTPException(
            422, "Candidate must come from a completed autonomous research cycle"
        )
    candidate = next(
        (
            c
            for c in run.results.get("candidates", [])
            if c.get("candidate_id") == payload.candidate_id
        ),
        None,
    )
    if (
        not candidate
        or candidate.get("lifecycle") != "validated"
        or candidate.get("holdout_status") != "sufficient_evidence"
    ):
        raise HTTPException(
            422, "Candidate has failed validation or lacks sufficient research evidence"
        )
    strategy_id = candidate.get("strategy_id")
    revision = candidate.get("strategy_revision")
    strategy = (
        strategies.get(strategy_id, revision) if strategy_id and revision else None
    )
    if strategy is None or strategy.definition.model_dump(mode="json") != candidate.get(
        "parameter_configuration"
    ):
        raise HTTPException(
            422, "The candidate strategy revision is unavailable or changed"
        )
    snapshot = research.get_snapshot(run.snapshot_id)
    if (
        snapshot is None
        or snapshot.manifest.interval != CandleInterval.DAILY
        or len(snapshot.manifest.instrument_ids) != 1
    ):
        raise HTTPException(422, "Candidate requires one daily instrument dataset")
    instrument_id = snapshot.manifest.instrument_ids[0]
    basis = snapshot.manifest.price_basis
    if basis.value != "unadjusted":
        raise HTTPException(
            422,
            "Paper trading requires an unadjusted-price research dataset; adjusted "
            "history cannot be mixed with execution-oriented prices.",
        )
    instrument = market.get_instrument(instrument_id)
    if instrument is None or not instrument.currency:
        raise HTTPException(422, "Candidate instrument currency is unavailable")
    try:
        require_experiment_eligible(instrument)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    if strategy.definition.price_basis != basis:
        raise HTTPException(
            422, "Candidate price basis does not match its research dataset"
        )
    candles = market.get_candles(instrument_id, CandleInterval.DAILY, price_basis=basis)
    last = max((c.session_date for c in candles if c.session_date), default=None)
    if last is None:
        raise HTTPException(
            422, "No local daily candles are available for this instrument"
        )
    try:
        return store.create(
            payload,
            candidate,
            strategy.definition,
            instrument_id,
            basis,
            instrument.currency,
            strategy_id,
            revision,
            last,
        )
    except (ValueError, TypeError) as error:
        raise HTTPException(422, str(error)) from error


@router.post("/sessions/{session_id}/{action}")
async def transition_session(
    session_id: str,
    action: str,
    store: Annotated[PaperTradingStore, Depends(get_store)],
):
    if action not in {"pause", "resume", "stop"}:
        raise HTTPException(404, "Unknown session action")
    try:
        result = store.transition(session_id, action)
    except ValueError as error:
        raise HTTPException(409, str(error)) from error
    if result is None:
        raise HTTPException(404, "Paper session not found")
    return result
