import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from backend.api.routes.data import router as data_router
from backend.api.routes.health import router as health_router
from backend.api.routes.research import router as research_router
from backend.api.routes.scanner import router as scanner_router
from backend.api.routes.strategies import router as strategies_router
from backend.data.research import SQLiteResearchStore
from backend.data.storage import SQLiteMarketDataStore
from backend.data.strategies import SQLiteStrategyStore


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
    try:
        yield
    finally:
        del application.state.market_data_store
        del application.state.strategy_store
        del application.state.research_store


app = FastAPI(title="Quant Lab API", lifespan=lifespan)
app.include_router(health_router)
app.include_router(data_router)
app.include_router(scanner_router)
app.include_router(strategies_router)
app.include_router(research_router)
