from datetime import UTC, date, datetime
from enum import StrEnum
from math import isfinite

from pydantic import BaseModel, ConfigDict, model_validator


class AssetType(StrEnum):
    STOCK = "stock"
    ETF = "etf"
    INDEX = "index"
    CRYPTO = "crypto"


class CandleInterval(StrEnum):
    DAILY = "1d"
    MINUTE_1 = "1m"
    MINUTE_5 = "5m"
    MINUTE_15 = "15m"
    MINUTE_30 = "30m"
    HOUR_1 = "1h"


class PriceBasis(StrEnum):
    UNADJUSTED = "unadjusted"
    ADJUSTED = "adjusted"


class Instrument(BaseModel):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    symbol: str
    name: str | None = None
    asset_type: AssetType = AssetType.STOCK
    exchange: str | None = None
    currency: str | None = None
    provider_symbol: str


class Candle(BaseModel):
    model_config = ConfigDict(frozen=True)

    symbol: str
    interval: CandleInterval
    price_basis: PriceBasis = PriceBasis.UNADJUSTED
    session_date: date | None = None
    timestamp_utc: datetime | None = None
    open: float
    high: float
    low: float
    close: float
    volume: float | None = None
    source: str

    @model_validator(mode="after")
    def validate_values(self) -> "Candle":
        if self.interval == CandleInterval.DAILY:
            if self.session_date is None or self.timestamp_utc is not None:
                raise ValueError("Daily candles require session_date only")
        else:
            if self.timestamp_utc is None or self.session_date is not None:
                raise ValueError("Intraday candles require timestamp_utc only")
            if self.timestamp_utc.tzinfo is None:
                raise ValueError("Intraday timestamp must include a timezone")
            object.__setattr__(
                self,
                "timestamp_utc",
                self.timestamp_utc.astimezone(UTC),
            )

        prices = (self.open, self.high, self.low, self.close)
        if not all(isfinite(value) and value > 0 for value in prices):
            raise ValueError("OHLC prices must be finite positive numbers")
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("High must be greater than or equal to other prices")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("Low must be less than or equal to other prices")
        if self.volume is not None and (not isfinite(self.volume) or self.volume < 0):
            raise ValueError("Volume must be finite and non-negative")
        if not self.symbol.strip() or not self.source.strip():
            raise ValueError("Symbol and source must not be empty")
        return self

    @property
    def ordering_key(self) -> date | datetime:
        key = self.session_date or self.timestamp_utc
        assert key is not None
        return key


class ImportRecord(BaseModel):
    import_id: int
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
