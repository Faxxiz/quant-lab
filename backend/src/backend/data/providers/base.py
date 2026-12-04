from abc import ABC, abstractmethod
from datetime import date
from typing import Any

from backend.data.models import Candle, CandleInterval, Instrument


class MarketDataProvider(ABC):
    """Provider boundary used by application services."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Stable source identifier stored with each candle."""

    def request_parameters(
        self,
        instrument: Instrument,
        interval: CandleInterval,
        start: date,
        end: date,
    ) -> dict[str, Any]:
        """Return the non-secret provider arguments used by fetch_history."""
        return {"interval": interval.value}

    @abstractmethod
    def fetch_history(
        self,
        instrument: Instrument,
        interval: CandleInterval,
        start: date,
        end: date,
    ) -> list[Candle]:
        """Fetch history for the inclusive local date range."""
