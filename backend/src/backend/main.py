import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from backend.api.routes.data import router as data_router
from backend.api.routes.health import router as health_router
from backend.api.routes.scanner import router as scanner_router
from backend.data.storage import SQLiteMarketDataStore


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    configured_path = os.environ.get("QUANT_LAB_DATABASE_PATH")
    database_path = (
        Path(configured_path)
        if configured_path
        else Path(__file__).resolve().parents[3] / "data" / "market_data.sqlite"
    )
    application.state.market_data_store = SQLiteMarketDataStore(database_path)
    try:
        yield
    finally:
        del application.state.market_data_store


app = FastAPI(title="Quant Lab API", lifespan=lifespan)
app.include_router(health_router)
app.include_router(data_router)
app.include_router(scanner_router)
