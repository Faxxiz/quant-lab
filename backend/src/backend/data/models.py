from datetime import UTC, date, datetime
from enum import StrEnum
from math import isfinite

from pydantic import BaseModel, ConfigDict, Field, model_validator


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


class ProviderIdentifier(BaseModel):
    provider_name: str
    provider_symbol: str
    exchange_identifier: str | None = None


class Instrument(BaseModel):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    instrument_id: int | None = None
    symbol: str
    name: str | None = None
    asset_type: AssetType = AssetType.STOCK
    exchange: str | None = None
    currency: str | None = None
    provider_symbol: str
    provider_identifiers: list[ProviderIdentifier] = Field(default_factory=list)


class Candle(BaseModel):
    model_config = ConfigDict(frozen=True)

    instrument_id: int | None = None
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
    created_import_id: int | None = None
    last_updated_import_id: int | None = None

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
    instrument_id: int | None = None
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
    provider_symbol: str | None = None
    provider_parameters: dict[str, object] | None = None


class DatasetIssue(BaseModel):
    code: str
    count: int


class DatasetCoverage(BaseModel):
    instrument_id: int
    symbol: str
    name: str | None
    asset_type: AssetType
    exchange: str | None
    currency: str | None
    provider_symbol: str
    interval: CandleInterval
    price_basis: PriceBasis
    first_date: str
    last_date: str
    candle_count: int
    latest_imported_at: datetime | None
    provider: str | None
    issues: list[DatasetIssue]

    @model_validator(mode="after")
    def validate_summary(self) -> "DatasetCoverage":
        if self.candle_count < 1:
            raise ValueError("A covered dataset must contain at least one candle")
        if bool(self.first_date) != bool(self.last_date):
            raise ValueError("Coverage date boundaries must both be present or absent")
        if self.first_date:
            if self.interval == CandleInterval.DAILY:
                date.fromisoformat(self.first_date)
                date.fromisoformat(self.last_date)
            else:
                first = datetime.fromisoformat(self.first_date)
                last = datetime.fromisoformat(self.last_date)
                if first.tzinfo is None or last.tzinfo is None:
                    raise ValueError(
                        "Intraday coverage boundaries must include timezone"
                    )
            if self.first_date > self.last_date:
                raise ValueError("Coverage start must not follow coverage end")
        if any(issue.count < 1 for issue in self.issues):
            raise ValueError("Dataset issue counts must be positive")
        return self


class DatasetHealthCheck(BaseModel):
    code: str
    status: str


class DatasetCoverageResponse(BaseModel):
    instrument_count: int
    candle_count: int
    datasets: list[DatasetCoverage]
    instruments_without_data: list[Instrument]
    checks: list[DatasetHealthCheck]

    @model_validator(mode="after")
    def validate_totals(self) -> "DatasetCoverageResponse":
        dataset_instruments = {dataset.instrument_id for dataset in self.datasets}
        dataset_identities = {
            (dataset.instrument_id, dataset.interval, dataset.price_basis)
            for dataset in self.datasets
        }
        empty_symbols = {
            instrument.instrument_id for instrument in self.instruments_without_data
        }
        if self.candle_count != sum(dataset.candle_count for dataset in self.datasets):
            raise ValueError("Coverage candle total does not match dataset totals")
        if self.instrument_count != len(dataset_instruments):
            raise ValueError("Coverage instrument count does not match datasets")
        if len(dataset_identities) != len(self.datasets):
            raise ValueError("Coverage contains duplicate dataset identities")
        if dataset_instruments & empty_symbols:
            raise ValueError("Instruments with datasets cannot be listed as empty")
        if len(empty_symbols) != len(self.instruments_without_data):
            raise ValueError("Empty instrument list contains duplicates")
        return self
