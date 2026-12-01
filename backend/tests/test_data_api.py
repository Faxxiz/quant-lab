import asyncio
from datetime import date
from threading import Event

import httpx
import pytest

from backend.api.routes.data import get_provider, get_store
from backend.data.models import Candle
from backend.data.providers.base import MarketDataProvider
from backend.data.storage import SQLiteMarketDataStore
from backend.main import app


class StubProvider(MarketDataProvider):
    def __init__(self) -> None:
        self.calls = 0

    @property
    def name(self) -> str:
        return "stub"

    def fetch_history(self, instrument, interval, start, end):
        self.calls += 1
        return [
            Candle(
                symbol=instrument.symbol,
                interval=interval,
                session_date=date(2026, 1, 2),
                open=10,
                high=12,
                low=9,
                close=11,
                volume=100,
                source=self.name,
            )
        ]


@pytest.fixture
def data_client(tmp_path):
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    provider = StubProvider()

    async def override_store() -> SQLiteMarketDataStore:
        return store

    async def override_provider() -> MarketDataProvider:
        return provider

    app.dependency_overrides[get_store] = override_store
    app.dependency_overrides[get_provider] = override_provider
    yield provider
    app.dependency_overrides.clear()


def request(method: str, url: str, **kwargs: object) -> httpx.Response:
    async def send() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            return await client.request(method, url, **kwargs)

    return asyncio.run(send())


def test_import_is_explicit_idempotent_and_retrievable(data_client) -> None:
    payload = {
        "symbol": "TEST",
        "start": "2026-01-01",
        "end": "2026-01-05",
    }

    first = request("POST", "/data/import", json=payload)
    second = request("POST", "/data/import", json=payload)

    assert first.status_code == 200
    assert first.json()["candles_received"] == 1
    assert second.json()["candles_saved"] == 1
    assert data_client.calls == 2
    assert request("GET", "/data/instruments").json()[0]["symbol"] == "TEST"
    candles = request("GET", "/data/candles?symbol=TEST").json()
    assert len(candles) == 1
    assert candles[0]["session_date"] == "2026-01-02"


def test_import_rejects_non_daily_interval(data_client) -> None:
    response = request(
        "POST",
        "/data/import",
        json={
            "symbol": "TEST",
            "interval": "5m",
            "start": "2026-01-01",
            "end": "2026-01-05",
        },
    )

    assert response.status_code == 422


def test_read_endpoint_rejects_reversed_date_range(data_client) -> None:
    response = request(
        "GET", "/data/candles?symbol=TEST&start=2026-01-05&end=2026-01-01"
    )

    assert response.status_code == 422


def test_import_rejects_provider_data_outside_requested_range(data_client) -> None:
    class OutOfRangeProvider(StubProvider):
        def fetch_history(self, instrument, interval, start, end):
            candles = super().fetch_history(instrument, interval, start, end)
            return [candles[0].model_copy(update={"session_date": date(2025, 1, 1)})]

    async def override_provider() -> MarketDataProvider:
        return OutOfRangeProvider()

    app.dependency_overrides[get_provider] = override_provider
    response = request(
        "POST",
        "/data/import",
        json={
            "symbol": "TEST",
            "start": "2026-01-01",
            "end": "2026-01-05",
        },
    )

    assert response.status_code == 502
    assert request("GET", "/data/instruments").json() == []


def test_health_remains_available_during_slow_market_data_import(data_client) -> None:
    class SlowProvider(StubProvider):
        def __init__(self) -> None:
            super().__init__()
            self.started = Event()
            self.release = Event()

        def fetch_history(self, instrument, interval, start, end):
            self.started.set()
            if not self.release.wait(timeout=2):
                raise RuntimeError("Test provider timed out waiting for release")
            return super().fetch_history(instrument, interval, start, end)

    provider = SlowProvider()

    async def override_provider() -> MarketDataProvider:
        return provider

    app.dependency_overrides[get_provider] = override_provider

    async def exercise_concurrent_requests() -> tuple[httpx.Response, httpx.Response]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            import_task = asyncio.create_task(
                client.post(
                    "/data/import",
                    json={
                        "symbol": "TEST",
                        "start": "2026-01-01",
                        "end": "2026-01-05",
                    },
                )
            )
            try:

                async def wait_until_provider_starts() -> None:
                    while not provider.started.is_set():
                        await asyncio.sleep(0.01)

                await asyncio.wait_for(wait_until_provider_starts(), timeout=1)
                assert not import_task.done()
                health_response = await client.get("/health")
            finally:
                provider.release.set()

            import_response = await import_task
            return health_response, import_response

    try:
        health_response, import_response = asyncio.run(exercise_concurrent_requests())
    finally:
        provider.release.set()

    assert health_response.status_code == 200
    assert import_response.status_code == 200
