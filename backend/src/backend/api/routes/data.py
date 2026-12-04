from calendar import monthrange
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.concurrency import run_in_threadpool

from backend.data.models import (
    AssetType,
    Candle,
    CandleInterval,
    DatasetCoverageResponse,
    ImportRecord,
    Instrument,
    PriceBasis,
    ProviderIdentifier,
)
from backend.data.providers.base import MarketDataProvider
from backend.data.storage import InstrumentIdentityError, SQLiteMarketDataStore
from backend.data.validation import normalize_candles

router = APIRouter(prefix="/data", tags=["market data"])
MAX_IMPORT_YEARS = 10


def tenth_anniversary(start: date) -> date | None:
    year = start.year + MAX_IMPORT_YEARS
    if year > date.max.year:
        return None
    day = min(start.day, monthrange(year, start.month)[1])
    return date(year, start.month, day)


class ImportRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    instrument_id: int | None = Field(default=None, gt=0)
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
        anniversary = tenth_anniversary(self.start)
        if anniversary is not None and self.end >= anniversary:
            raise ValueError("Requested date range must be shorter than 10 years")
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
    import_id: int
    instrument_id: int
    symbol: str
    interval: CandleInterval
    requested_start: date
    requested_end: date
    candles_received: int
    candles_inserted: int
    candles_updated: int
    candles_unchanged: int
    source: str
    price_basis: PriceBasis
    imported_at: datetime
    provider_symbol: str | None
    provider_parameters: dict[str, object] | None


async def get_store(request: Request) -> SQLiteMarketDataStore:
    return request.app.state.market_data_store


async def get_provider() -> MarketDataProvider:
    from backend.data.providers.yfinance_provider import YFinanceProvider

    return YFinanceProvider()


@router.post("/import", response_model=ImportResponse)
async def import_history(
    request: ImportRequest,
    store: Annotated[SQLiteMarketDataStore, Depends(get_store)],
    provider: Annotated[MarketDataProvider, Depends(get_provider)],
) -> ImportResponse:
    try:
        instrument = _import_instrument(request, store, provider.name)
    except InstrumentIdentityError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    provider_parameters = {
        "provider_name": provider.name,
        "provider_symbol": instrument.provider_symbol,
        "interval": request.interval.value,
        "price_basis": PriceBasis.ADJUSTED.value,
        "parameters": provider.request_parameters(
            instrument, request.interval, request.start, request.end
        ),
    }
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

    if any(candle.price_basis != PriceBasis.ADJUSTED for candle in normalized):
        raise HTTPException(
            status_code=502,
            detail="Provider returned candles with an unexpected price basis",
        )
    try:
        return store.save_import(
            instrument,
            normalized,
            requested_start=request.start,
            requested_end=request.end,
            source=provider.name,
            price_basis=PriceBasis.ADJUSTED,
            imported_at=datetime.now(UTC),
            provider_parameters=provider_parameters,
        )
    except InstrumentIdentityError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except (RuntimeError, ValueError) as error:
        raise HTTPException(
            status_code=500, detail="Could not persist market data"
        ) from error


@router.get("/imports", response_model=list[ImportRecord])
async def list_imports(
    store: Annotated[SQLiteMarketDataStore, Depends(get_store)],
    symbol: Annotated[str | None, Query(min_length=1)] = None,
    instrument_id: Annotated[int | None, Query(gt=0)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[ImportRecord]:
    try:
        return store.get_imports(
            symbol=symbol, instrument_id=instrument_id, limit=limit
        )
    except InstrumentIdentityError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/instruments", response_model=list[Instrument])
async def list_instruments(
    store: Annotated[SQLiteMarketDataStore, Depends(get_store)],
) -> list[Instrument]:
    return store.list_instruments()


@router.get("/coverage", response_model=DatasetCoverageResponse)
async def dataset_coverage(
    store: Annotated[SQLiteMarketDataStore, Depends(get_store)],
) -> DatasetCoverageResponse:
    return store.get_coverage()


@router.get("/candles", response_model=list[Candle])
async def list_candles(
    store: Annotated[SQLiteMarketDataStore, Depends(get_store)],
    symbol: Annotated[str | None, Query(min_length=1)] = None,
    instrument_id: Annotated[int | None, Query(gt=0)] = None,
    interval: CandleInterval = CandleInterval.DAILY,
    price_basis: PriceBasis = PriceBasis.ADJUSTED,
    start: date | None = None,
    end: date | None = None,
) -> list[Candle]:
    if symbol is None and instrument_id is None:
        raise HTTPException(
            status_code=422, detail="symbol or instrument_id is required"
        )
    if instrument_id is not None:
        instrument = store.get_instrument(instrument_id)
        if instrument is None:
            raise HTTPException(
                status_code=404, detail="Instrument is not stored locally"
            )
        if symbol is not None and instrument.symbol != symbol:
            raise HTTPException(
                status_code=409, detail="Instrument ID and symbol conflict"
            )
        identity: str | int = instrument_id
    else:
        matches = store.find_instruments_by_symbol(symbol or "")
        if len(matches) > 1:
            raise HTTPException(
                status_code=409, detail="Symbol is ambiguous; supply instrument_id"
            )
        identity = symbol or ""
    if start is not None and end is not None and start > end:
        raise HTTPException(status_code=422, detail="start must be on or before end")
    try:
        return store.get_candles(identity, interval, start, end, price_basis)
    except InstrumentIdentityError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


def _import_instrument(
    request: ImportRequest,
    store: SQLiteMarketDataStore,
    provider_name: str,
) -> Instrument:
    if request.instrument_id is not None:
        instrument = store.get_instrument(request.instrument_id)
        if instrument is None:
            raise InstrumentIdentityError("Instrument ID is not stored locally")
        if instrument.symbol != request.symbol:
            raise InstrumentIdentityError("Instrument ID and symbol conflict")
        identifiers = [
            item
            for item in instrument.provider_identifiers
            if item.provider_name == provider_name
        ]
        provider_symbol = request.provider_symbol
        if provider_symbol is None:
            if len(identifiers) == 1:
                provider_symbol = identifiers[0].provider_symbol
            elif len(identifiers) > 1:
                raise InstrumentIdentityError(
                    "Instrument has multiple provider identifiers; "
                    "supply provider_symbol"
                )
            else:
                provider_symbol = instrument.provider_symbol
        exchange = request.exchange or instrument.exchange
        if (
            request.exchange
            and instrument.exchange
            and request.exchange != instrument.exchange
        ):
            raise InstrumentIdentityError("Instrument ID and exchange conflict")
        return instrument.model_copy(
            update={
                "provider_symbol": provider_symbol,
                "exchange": exchange,
                "currency": request.currency or instrument.currency,
                "name": request.name or instrument.name,
                "provider_identifiers": [
                    *instrument.provider_identifiers,
                    ProviderIdentifier(
                        provider_name=provider_name,
                        provider_symbol=provider_symbol,
                        exchange_identifier=exchange,
                    ),
                ],
            }
        )

    matches = store.find_instruments_by_symbol(request.symbol)
    provider_symbol = request.provider_symbol or request.symbol
    mapped = []
    for existing in matches:
        provider_keys = [
            key
            for key in existing.provider_identifiers
            if key.provider_name == provider_name
            and key.provider_symbol == provider_symbol
            and (
                request.exchange is None
                or key.exchange_identifier in (None, request.exchange)
            )
        ]
        if provider_keys or (
            not existing.provider_identifiers
            and existing.provider_symbol == provider_symbol
            and (request.exchange is None or existing.exchange == request.exchange)
        ):
            mapped.append(existing)
    if len(mapped) > 1:
        raise InstrumentIdentityError(
            "Provider mapping is ambiguous; supply instrument_id"
        )
    if len(mapped) == 1:
        existing = mapped[0]
        if (
            "asset_type" in request.model_fields_set
            and existing.asset_type != request.asset_type
        ):
            raise InstrumentIdentityError(
                "Symbol already exists with a different asset type"
            )
        if (
            request.currency
            and existing.currency
            and request.currency != existing.currency
        ):
            raise InstrumentIdentityError(
                "Symbol already exists with a different currency"
            )
        identifier = next(
            (
                key
                for key in existing.provider_identifiers
                if key.provider_name == provider_name
                and key.provider_symbol == provider_symbol
            ),
            None,
        )
        return existing.model_copy(
            update={
                "provider_symbol": provider_symbol,
                "exchange": request.exchange or existing.exchange,
                "currency": request.currency or existing.currency,
                "name": request.name or existing.name,
                "provider_identifiers": [
                    *existing.provider_identifiers,
                    ProviderIdentifier(
                        provider_name=provider_name,
                        provider_symbol=provider_symbol,
                        exchange_identifier=(
                            identifier.exchange_identifier
                            if identifier
                            else request.exchange or existing.exchange
                        ),
                    ),
                ],
            }
        )
    if len(matches) > 1 and request.provider_symbol is None:
        raise InstrumentIdentityError("Symbol is ambiguous; supply instrument_id")
    if len(matches) == 1 and request.provider_symbol is None:
        existing = matches[0]
        if (
            request.exchange
            and existing.exchange
            and request.exchange != existing.exchange
        ):
            raise InstrumentIdentityError(
                "A distinct provider_symbol is required for another listing"
            )
        if (
            "asset_type" in request.model_fields_set
            and existing.asset_type != request.asset_type
        ):
            raise InstrumentIdentityError(
                "Symbol already exists with a different asset type"
            )
        return existing.model_copy(
            update={
                "exchange": request.exchange or existing.exchange,
                "currency": request.currency or existing.currency,
                "name": request.name or existing.name,
            }
        )

    instrument = request.to_instrument()
    return instrument.model_copy(
        update={
            "provider_identifiers": [
                ProviderIdentifier(
                    provider_name=provider_name,
                    provider_symbol=provider_symbol,
                    exchange_identifier=request.exchange,
                )
            ]
        }
    )
