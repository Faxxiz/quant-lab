import asyncio
import json
import os
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from backend.api.routes.agent import router as agent_router
from backend.api.routes.data import router as data_router
from backend.api.routes.health import router as health_router
from backend.api.routes.paper_trading import router as paper_trading_router
from backend.api.routes.research import router as research_router
from backend.api.routes.scanner import router as scanner_router
from backend.api.routes.strategies import router as strategies_router
from backend.data.agent_runtime import AgentRuntime, AgentStore
from backend.data.market_data_scheduler import MarketDataScheduler
from backend.data.models import CandleInterval
from backend.data.paper_trading import PaperTradingStore
from backend.data.research import ResearchRunStatusUpdate, SQLiteResearchStore
from backend.data.storage import SQLiteMarketDataStore
from backend.data.strategies import SQLiteStrategyStore, StrategyDefinition


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    configured_path = os.environ.get("QUANT_LAB_DATABASE_PATH")
    database_path = (
        Path(configured_path)
        if configured_path
        else Path(__file__).resolve().parents[3] / "data" / "market_data.sqlite"
    )
    application.state.market_data_store = SQLiteMarketDataStore(database_path)
    application.state.strategy_store = SQLiteStrategyStore(database_path)
    application.state.research_store = SQLiteResearchStore(database_path)
    application.state.paper_trading_store = PaperTradingStore(database_path)
    application.state.agent_store = AgentStore(database_path)
    application.state.agent_store.recover()
    application.state.agent_runtime = AgentRuntime(
        application.state.agent_store,
        application.state.market_data_store,
        application.state.research_store,
    )
    application.state.market_data_scheduler = MarketDataScheduler(
        application.state.market_data_store, application.state.paper_trading_store
    )
    application.state.market_data_scheduler.start()
    application.state.agent_executor = ThreadPoolExecutor(
        max_workers=1, thread_name_prefix="quant-research"
    )
    application.state.agent_cancel = {}
    application.state.agent_async_lock = asyncio.Lock()
    for run in application.state.research_store.list_runs(500):
        is_agent_record = (
            run.configuration.get("kind") == "autonomous_agent"
            or "agent_cycle_id" in run.configuration
        )
        if is_agent_record and run.status.value in {
            "created",
            "queued",
            "running",
        }:
            if run.status.value == "created":
                application.state.research_store.update_run(
                    run.run_id, ResearchRunStatusUpdate(status="queued")
                )
            application.state.research_store.update_run(
                run.run_id,
                ResearchRunStatusUpdate(
                    status="failed",
                    warnings=[
                        "Process restarted before this research operation "
                        "finished; marked interrupted."
                    ],
                    results={
                        **run.results,
                        "phase": "interrupted",
                        "error": "Application restarted.",
                    },
                ),
            )

    async def paper_poll() -> None:
        while True:
            for session in application.state.paper_trading_store.list():
                if session["status"] != "active":
                    continue
                try:
                    candles = application.state.market_data_store.get_candles(
                        session["instrument_id"],
                        CandleInterval.DAILY,
                        price_basis=session["price_basis"],
                    )
                    definition = StrategyDefinition.model_validate(
                        json.loads(session["definition_json"])
                    )
                    await asyncio.to_thread(
                        application.state.paper_trading_store.process,
                        session["session_id"],
                        candles,
                        definition,
                    )
                except Exception as error:
                    application.state.paper_trading_store.mark_error(
                        session["session_id"], str(error)
                    )
                    continue
            await asyncio.sleep(30)

    paper_task = asyncio.create_task(paper_poll(), name="paper-trading-poll")
    try:
        yield
    finally:
        await application.state.agent_runtime.shutdown()
        application.state.market_data_scheduler.stop()
        paper_task.cancel()
        await asyncio.gather(paper_task, return_exceptions=True)
        application.state.agent_executor.shutdown(wait=False, cancel_futures=True)
        del application.state.market_data_store
        del application.state.strategy_store
        del application.state.research_store


app = FastAPI(title="Quant Lab API", lifespan=lifespan)
app.include_router(health_router)
app.include_router(data_router)
app.include_router(scanner_router)
app.include_router(strategies_router)
app.include_router(research_router)
app.include_router(paper_trading_router)
app.include_router(agent_router)
