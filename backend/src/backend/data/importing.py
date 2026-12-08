"""Shared validated market-data import operation used by API and scheduler."""

from datetime import UTC, date, datetime

from backend.data.models import CandleInterval, Instrument, PriceBasis
from backend.data.providers.base import MarketDataProvider
from backend.data.storage import SQLiteMarketDataStore
from backend.data.validation import normalize_candles


def import_daily_history(
    store: SQLiteMarketDataStore,
    provider: MarketDataProvider,
    instrument: Instrument,
    start: date,
    end: date,
    price_basis: PriceBasis = PriceBasis.ADJUSTED,
):
    """Fetch, validate, and atomically persist provider candles with provenance."""
    interval = CandleInterval.DAILY
    parameters = {
        "provider_name": provider.name,
        "provider_symbol": instrument.provider_symbol,
        "interval": interval.value,
        "price_basis": price_basis.value,
        "parameters": provider.request_parameters(instrument, interval, start, end),
    }
    candles = normalize_candles(
        provider.fetch_history(instrument, interval, start, end)
    )
    if any(
        candle.symbol != instrument.symbol
        or candle.interval != interval
        or candle.session_date is None
        or not start <= candle.session_date <= end
        or candle.source != provider.name
        or candle.price_basis != price_basis
        for candle in candles
    ):
        raise ValueError(
            "Provider returned candles outside the requested data contract"
        )
    return store.save_import(
        instrument,
        candles,
        requested_start=start,
        requested_end=end,
        source=provider.name,
        price_basis=price_basis,
        imported_at=datetime.now(UTC),
        provider_parameters=parameters,
    )
