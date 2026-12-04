"""Isolated API entry point for browser tests; never uses Yahoo Finance."""

import os
import tempfile
from datetime import timedelta
from pathlib import Path

import uvicorn

database_path_value = os.environ.get("QUANT_LAB_E2E_DATABASE_PATH")
if not database_path_value:
    raise RuntimeError(
        "QUANT_LAB_E2E_DATABASE_PATH must point to a temporary test database"
    )

database_path = Path(database_path_value).resolve()
normal_database_path = (
    Path(__file__).resolve().parents[3] / "data" / "market_data.sqlite"
)
if database_path == normal_database_path.resolve():
    raise RuntimeError("The E2E server refuses to open the development database")
if Path(tempfile.gettempdir()).resolve() not in database_path.parents:
    raise RuntimeError("The E2E database must be inside the system temporary directory")
os.environ["QUANT_LAB_DATABASE_PATH"] = str(database_path)

from backend.api.routes.data import get_provider  # noqa: E402
from backend.data.models import Candle, CandleInterval, PriceBasis  # noqa: E402
from backend.data.providers.base import MarketDataProvider  # noqa: E402
from backend.main import app  # noqa: E402


class DeterministicE2EProvider(MarketDataProvider):
    @property
    def name(self) -> str:
        return "e2e-stub"

    def fetch_history(self, instrument, interval, start, end):
        candles = []
        current = start
        index = 0
        while current <= end:
            close = 100.0 + index
            candles.append(
                Candle(
                    symbol=instrument.symbol,
                    interval=CandleInterval.DAILY,
                    price_basis=PriceBasis.ADJUSTED,
                    session_date=current,
                    open=close,
                    high=close + 1,
                    low=close - 1,
                    close=close,
                    volume=1000 + index,
                    source=self.name,
                )
            )
            current += timedelta(days=1)
            index += 1
        return candles


async def e2e_provider() -> MarketDataProvider:
    return DeterministicE2EProvider()


app.dependency_overrides[get_provider] = e2e_provider


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
