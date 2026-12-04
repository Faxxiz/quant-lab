from datetime import date
from math import isfinite
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, ValidationError

from backend.api.routes.data import get_store
from backend.data.indicators import ema, macd, rsi, sma
from backend.data.models import AssetType, CandleInterval, PriceBasis
from backend.data.storage import SQLiteMarketDataStore

router = APIRouter(prefix="/data/scanner", tags=["market scanner"])
Availability = Literal["available", "warm_up", "calculation_error"]
SortBy = Literal[
    "date", "close", "sma", "ema", "rsi", "macd", "macd_signal", "macd_histogram"
]
SortDirection = Literal["asc", "desc"]


class IndicatorParameters(BaseModel):
    model_config = ConfigDict(frozen=True)

    sma_period: int | None
    ema_period: int | None
    rsi_period: int | None
    macd_fast_period: int | None
    macd_slow_period: int | None
    macd_signal_period: int | None


class IndicatorConventions(BaseModel):
    ema: str
    rsi: str
    macd: str
    missing_values: str


class ScannerRow(BaseModel):
    date: str
    close: float
    sma: float | None = None
    ema: float | None = None
    rsi: float | None = None
    macd: float | None = None
    macd_signal: float | None = None
    macd_histogram: float | None = None
    availability: dict[str, Availability | None]


class ScannerResponse(BaseModel):
    instrument_id: int
    instrument: dict[str, object]
    interval: CandleInterval
    price_basis: PriceBasis
    parameters: IndicatorParameters
    conventions: IndicatorConventions
    rows: list[ScannerRow]
    total_rows: int
    page: int
    page_size: int
    sort_by: SortBy
    sort_direction: SortDirection


@router.get("", response_model=ScannerResponse)
async def scan_instrument(
    store: Annotated[SQLiteMarketDataStore, Depends(get_store)],
    symbol: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
    instrument_id: Annotated[int | None, Query(gt=0)] = None,
    interval: CandleInterval = CandleInterval.DAILY,
    price_basis: PriceBasis = PriceBasis.ADJUSTED,
    asset_type: AssetType | None = None,
    include_sma: bool = True,
    include_ema: bool = True,
    include_rsi: bool = True,
    include_macd: bool = True,
    sma_period: Annotated[int, Query(ge=1, le=500)] = 20,
    ema_period: Annotated[int, Query(ge=1, le=500)] = 20,
    rsi_period: Annotated[int, Query(ge=1, le=500)] = 14,
    macd_fast_period: Annotated[int, Query(ge=1, le=500)] = 12,
    macd_slow_period: Annotated[int, Query(ge=2, le=500)] = 26,
    macd_signal_period: Annotated[int, Query(ge=1, le=500)] = 9,
    start: date | None = None,
    end: date | None = None,
    sort_by: SortBy = "date",
    sort_direction: SortDirection = "desc",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=500)] = 50,
) -> ScannerResponse:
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
    else:
        matches = store.find_instruments_by_symbol(symbol or "")
        if len(matches) > 1:
            raise HTTPException(
                status_code=409, detail="Symbol is ambiguous; supply instrument_id"
            )
        instrument = matches[0] if matches else None
        if instrument is None:
            raise HTTPException(
                status_code=404, detail="Instrument is not stored locally"
            )
    if start is not None and end is not None and start > end:
        raise HTTPException(status_code=422, detail="start must be on or before end")
    if include_macd and macd_fast_period >= macd_slow_period:
        raise HTTPException(
            status_code=422,
            detail="macd_fast_period must be less than macd_slow_period",
        )
    if asset_type is not None and instrument.asset_type != asset_type:
        raise HTTPException(status_code=404, detail="Instrument is not stored locally")
    if interval != CandleInterval.DAILY:
        raise HTTPException(
            status_code=422, detail="Scanner currently supports daily candles only"
        )
    try:
        candles = store.get_candles(
            instrument.instrument_id or 0,
            CandleInterval.DAILY,
            None,
            None,
            price_basis,
        )
    except (ValidationError, ValueError) as error:
        raise HTTPException(
            status_code=500,
            detail=(
                "Stored candle data failed validation. Review this dataset in "
                "Market Data before calculating indicators."
            ),
        ) from error
    closes = [candle.close for candle in candles]
    sma_values = sma(closes, sma_period) if include_sma else [None] * len(closes)
    ema_values = ema(closes, ema_period) if include_ema else [None] * len(closes)
    rsi_values = rsi(closes, rsi_period) if include_rsi else [None] * len(closes)
    macd_values, signal_values, histogram_values = (
        macd(closes, macd_fast_period, macd_slow_period, macd_signal_period)
        if include_macd
        else ([None] * len(closes),) * 3
    )
    parameters = IndicatorParameters(
        sma_period=sma_period if include_sma else None,
        ema_period=ema_period if include_ema else None,
        rsi_period=rsi_period if include_rsi else None,
        macd_fast_period=macd_fast_period if include_macd else None,
        macd_slow_period=macd_slow_period if include_macd else None,
        macd_signal_period=macd_signal_period if include_macd else None,
    )
    warmup_starts = {
        "sma": sma_period - 1,
        "ema": ema_period - 1,
        "rsi": rsi_period,
        "macd": macd_slow_period - 1,
        "macd_signal": macd_slow_period + macd_signal_period - 2,
        "macd_histogram": macd_slow_period + macd_signal_period - 2,
    }
    series = {
        "sma": sma_values,
        "ema": ema_values,
        "rsi": rsi_values,
        "macd": macd_values,
        "macd_signal": signal_values,
        "macd_histogram": histogram_values,
    }
    enabled = {
        "sma": include_sma,
        "ema": include_ema,
        "rsi": include_rsi,
        "macd": include_macd,
        "macd_signal": include_macd,
        "macd_histogram": include_macd,
    }

    def safe_value(name: str, index: int) -> float | None:
        value = series[name][index]
        return value if value is not None and isfinite(value) else None

    def availability(name: str, index: int) -> Availability | None:
        if not enabled[name]:
            return None
        value = safe_value(name, index)
        if index < warmup_starts[name]:
            return "warm_up"
        return "available" if value is not None else "calculation_error"

    rows = []
    for index, candle in enumerate(candles):
        values = {name: safe_value(name, index) for name in series}
        rows.append(
            ScannerRow(
                date=candle.session_date.isoformat(),
                close=candle.close,
                **values,
                availability={name: availability(name, index) for name in series},
            )
        )
    # Indicators above use the complete chronological series. Apply display
    # filtering and pagination only after every row has its full-history values.
    rows = [
        row
        for row in rows
        if (start is None or date.fromisoformat(row.date) >= start)
        and (end is None or date.fromisoformat(row.date) <= end)
    ]
    total_rows = len(rows)
    if sort_by == "date":
        rows.sort(key=lambda row: row.date, reverse=sort_direction == "desc")
    else:
        # Stable passes keep nulls last in both directions and dates ascending
        # as the deterministic tie-breaker for equal non-null indicator values.
        value_rows = [row for row in rows if getattr(row, sort_by) is not None]
        null_rows = [row for row in rows if getattr(row, sort_by) is None]
        value_rows.sort(key=lambda row: row.date)
        value_rows.sort(
            key=lambda row: getattr(row, sort_by),
            reverse=sort_direction == "desc",
        )
        null_rows.sort(key=lambda row: row.date)
        rows = value_rows + null_rows
    page_count = (total_rows + page_size - 1) // page_size
    page = min(page, max(page_count, 1))
    rows = rows[(page - 1) * page_size : page * page_size]
    return ScannerResponse(
        instrument_id=instrument.instrument_id or 0,
        instrument=instrument.model_dump(mode="json"),
        interval=CandleInterval.DAILY,
        price_basis=price_basis,
        parameters=parameters,
        conventions=IndicatorConventions(
            ema=(
                "SMA seed over the first period closes; alpha=2/(period+1); "
                "subsequent EMA=alpha*close+(1-alpha)*previous EMA."
            ),
            rsi=(
                "Wilder RSI: seed average gains/losses over the first period "
                "changes, then smooth by ((period-1)*previous+current)/period; "
                "both zero maps to 50, zero loss to 100, zero gain to 0."
            ),
            macd=(
                "Fast and slow EMAs use the EMA convention above; signal is "
                "an EMA of MACD, SMA-seeded from its first signal-period "
                "values; histogram=MACD-signal."
            ),
            missing_values=(
                "Each indicator value has availability metadata: warm_up means "
                "the required prior observations have not accumulated; "
                "calculation_error means a value was expected but unavailable. "
                "Stored closes are validated; inputs are never filled or fetched."
            ),
        ),
        rows=rows,
        total_rows=total_rows,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_direction=sort_direction,
    )
