import os
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.concurrency import run_in_threadpool

from backend.data.models import AssetType, Candle, CandleInterval, Instrument
from backend.data.providers.base import MarketDataProvider
from backend.data.storage import SQLiteMarketDataStore
from backend.data.validation import normalize_candles

router = APIRouter(prefix="/data", tags=["market data"])


class ImportRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    symbol: str = Field(min_length=1, max_length=32)
    provider_symbol: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = None
    asset_type: AssetType = AssetType.STOCK
    exchange: str | None = None
    currency: str | None = None
    interval: CandleInterval = CandleInterval.DAILY
    start: date
    end: date

    @model_validator(mode="after")
    def validate_request(self) -> "ImportRequest":
        if self.interval != CandleInterval.DAILY:
            raise ValueError("Historical imports currently support daily candles only")
        if self.end < self.start:
            raise ValueError("End date must be on or after start date")
        return self

    def to_instrument(self) -> Instrument:
        return Instrument(
            symbol=self.symbol,
            provider_symbol=self.provider_symbol or self.symbol,
            name=self.name,
            asset_type=self.asset_type,
            exchange=self.exchange,
            currency=self.currency,
        )


class ImportResponse(BaseModel):
    symbol: str
    interval: CandleInterval
    requested_start: date
    requested_end: date
    candles_received: int
    candles_saved: int
    source: str


async def get_store() -> SQLiteMarketDataStore:
    configured_path = os.environ.get("QUANT_LAB_DATABASE_PATH")
    database_path = (
        Path(configured_path)
        if configured_path
        else Path(__file__).resolve().parents[5] / "data" / "market_data.sqlite"
    )
    return SQLiteMarketDataStore(database_path)


async def get_provider() -> MarketDataProvider:
    from backend.data.providers.yfinance_provider import YFinanceProvider

    return YFinanceProvider()


@router.post("/import", response_model=ImportResponse)
async def import_history(
    request: ImportRequest,
    store: Annotated[SQLiteMarketDataStore, Depends(get_store)],
    provider: Annotated[MarketDataProvider, Depends(get_provider)],
) -> ImportResponse:
    instrument = request.to_instrument()
    try:
        candles = await run_in_threadpool(
            provider.fetch_history,
            instrument,
            request.interval,
            request.start,
            request.end,
        )
        normalized = normalize_candles(candles)
        if any(
            candle.symbol != instrument.symbol
            or candle.interval != request.interval
            or candle.session_date is None
            or not request.start <= candle.session_date <= request.end
            or candle.source != provider.name
            for candle in normalized
        ):
            raise ValueError(
                "Provider returned candles outside the requested data contract"
            )
    except (RuntimeError, ValueError) as error:
        raise HTTPException(status_code=502, detail=str(error)) from error

    store.save_instrument(instrument)
    saved = store.save_candles(normalized)
    return ImportResponse(
        symbol=request.symbol,
        interval=request.interval,
        requested_start=request.start,
        requested_end=request.end,
        candles_received=len(normalized),
        candles_saved=saved,
        source=provider.name,
    )


@router.get("/instruments", response_model=list[Instrument])
async def list_instruments(
    store: Annotated[SQLiteMarketDataStore, Depends(get_store)],
) -> list[Instrument]:
    return store.list_instruments()


@router.get("/candles", response_model=list[Candle])
async def list_candles(
    symbol: Annotated[str, Query(min_length=1)],
    store: Annotated[SQLiteMarketDataStore, Depends(get_store)],
    interval: CandleInterval = CandleInterval.DAILY,
    start: date | None = None,
    end: date | None = None,
) -> list[Candle]:
    if start is not None and end is not None and start > end:
        raise HTTPException(status_code=422, detail="start must be on or before end")
    return store.get_candles(symbol, interval, start, end)
