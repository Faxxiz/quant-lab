from datetime import date, timedelta

import yfinance as yf

from backend.data.models import (
    AssetType,
    Candle,
    CandleInterval,
    Instrument,
    PriceBasis,
)
from backend.data.providers.base import MarketDataProvider
from backend.data.validation import normalize_candles


class YFinanceProvider(MarketDataProvider):
    def __init__(self, price_basis: PriceBasis = PriceBasis.ADJUSTED) -> None:
        self.price_basis = price_basis

    @property
    def name(self) -> str:
        return "yfinance"

    def request_parameters(self, instrument, interval, start, end):
        return {
            "start": start.isoformat(),
            "end": (end + timedelta(days=1)).isoformat(),
            "interval": interval.value,
            "auto_adjust": self.price_basis == PriceBasis.ADJUSTED,
            "actions": False,
            "raise_errors": True,
        }

    def fetch_history(
        self,
        instrument: Instrument,
        interval: CandleInterval,
        start: date,
        end: date,
    ) -> list[Candle]:
        if interval != CandleInterval.DAILY:
            raise ValueError("The initial yfinance adapter supports daily data only")
        if end < start:
            raise ValueError("End date must be on or after start date")

        try:
            history = yf.Ticker(instrument.provider_symbol).history(
                **self.request_parameters(instrument, interval, start, end)
            )
        except Exception as error:
            raise RuntimeError(f"yfinance history request failed: {error}") from error

        candles: list[Candle] = []
        for timestamp, row in history.iterrows():
            volume_value = row.get("Volume")
            volume = None
            if volume_value is not None:
                try:
                    if volume_value == volume_value:
                        volume = float(volume_value)
                except (TypeError, ValueError):
                    volume = None
            if volume is None and instrument.asset_type != AssetType.INDEX:
                raise ValueError(
                    "Missing or invalid volume in provider data for "
                    f"{instrument.symbol}"
                )
            try:
                candle = Candle(
                    symbol=instrument.symbol,
                    interval=interval,
                    price_basis=self.price_basis,
                    session_date=timestamp.date(),
                    open=float(row["Open"]),
                    high=float(row["High"]),
                    low=float(row["Low"]),
                    close=float(row["Close"]),
                    volume=volume,
                    source=self.name,
                )
            except (KeyError, TypeError, ValueError) as error:
                raise ValueError(
                    f"Invalid OHLCV row received for {instrument.symbol}: {error}"
                ) from error
            candles.append(candle)
        return normalize_candles(candles)
