from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from backend.data.models import (
    Candle,
    CandleInterval,
    DatasetCoverage,
    DatasetCoverageResponse,
    PriceBasis,
)
from backend.data.validation import normalize_candles


def daily_candle(day: int, **overrides: object) -> Candle:
    values: dict[str, object] = {
        "symbol": "TEST",
        "interval": CandleInterval.DAILY,
        "session_date": date(2026, 1, day),
        "open": 10.0,
        "high": 12.0,
        "low": 9.0,
        "close": 11.0,
        "volume": 100.0,
        "source": "test-provider",
    }
    values.update(overrides)
    return Candle.model_validate(values)


def test_daily_candle_uses_session_date_without_utc_timestamp() -> None:
    candle = daily_candle(2)

    assert candle.session_date == date(2026, 1, 2)
    assert candle.timestamp_utc is None


def test_intraday_candle_normalizes_aware_timestamp_to_utc() -> None:
    local_time = datetime(2026, 1, 2, 9, tzinfo=timezone(timedelta(hours=1)))
    candle = Candle(
        symbol="TEST",
        interval=CandleInterval.MINUTE_5,
        timestamp_utc=local_time,
        open=10,
        high=12,
        low=9,
        close=11,
        volume=3,
        source="test-provider",
    )

    assert candle.timestamp_utc == datetime(2026, 1, 2, 8, tzinfo=UTC)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"high": 10.5}, "High"),
        ({"high": 8}, "High"),
        ({"low": 11.5}, "Low"),
        ({"open": -1}, "finite positive"),
        ({"open": 0}, "finite positive"),
        ({"open": float("inf")}, "finite positive"),
        ({"volume": float("inf")}, "finite and non-negative"),
        ({"volume": -1}, "Volume"),
        ({"open": float("nan")}, "finite"),
        ({"session_date": None}, "session_date"),
    ],
)
def test_invalid_candles_are_rejected(
    overrides: dict[str, object], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        daily_candle(2, **overrides)


def test_intraday_candle_requires_timezone() -> None:
    with pytest.raises(ValidationError, match="timezone"):
        Candle(
            symbol="TEST",
            interval=CandleInterval.MINUTE_5,
            timestamp_utc=datetime(2026, 1, 2),
            open=10,
            high=12,
            low=9,
            close=11,
            source="test-provider",
        )


def test_normalization_sorts_and_rejects_duplicate_keys() -> None:
    later, earlier = daily_candle(2), daily_candle(1)

    assert normalize_candles([later, earlier]) == [earlier, later]
    with pytest.raises(ValueError, match="Duplicate"):
        normalize_candles([earlier, earlier])


def test_normalization_allows_both_price_bases_for_the_same_session() -> None:
    unadjusted = daily_candle(2)
    adjusted = unadjusted.model_copy(update={"price_basis": PriceBasis.ADJUSTED})

    assert normalize_candles([unadjusted, adjusted]) == [adjusted, unadjusted]


def test_coverage_response_validation_checks_totals_and_dataset_identity() -> None:
    adjusted = DatasetCoverage(
        instrument_id=1,
        symbol="TEST",
        name=None,
        asset_type="stock",
        exchange=None,
        currency=None,
        provider_symbol="TEST",
        interval="1d",
        price_basis="adjusted",
        first_date="2026-01-02",
        last_date="2026-01-02",
        candle_count=1,
        latest_imported_at=None,
        provider="local",
        issues=[],
    )
    unadjusted = adjusted.model_copy(update={"price_basis": PriceBasis.UNADJUSTED})
    response = DatasetCoverageResponse(
        instrument_count=1,
        candle_count=2,
        datasets=[adjusted, unadjusted],
        instruments_without_data=[],
        checks=[],
    )

    assert response.instrument_count == 1
    with pytest.raises(ValidationError, match="candle total"):
        DatasetCoverageResponse(
            instrument_count=1,
            candle_count=1,
            datasets=[adjusted, unadjusted],
            instruments_without_data=[],
            checks=[],
        )
