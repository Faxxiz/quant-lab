import asyncio
import sqlite3
from datetime import date
from threading import Event

import httpx
import pytest

from backend.api.routes.data import ImportRequest, get_provider, get_store
from backend.data.models import Candle, Instrument, PriceBasis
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
        candles = [
            Candle(
                symbol=instrument.symbol,
                interval=interval,
                price_basis=PriceBasis.ADJUSTED,
                session_date=date(2026, 1, 2),
                open=10,
                high=12,
                low=9,
                close=11,
                volume=100,
                source=self.name,
            )
        ]
        return candles


@pytest.fixture
def data_client(tmp_path):
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    provider = StubProvider()
    provider.store = store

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


def test_store_initializes_once_at_startup_and_keeps_unique_indexes(
    tmp_path, monkeypatch
) -> None:
    database_path = tmp_path / "market.sqlite"
    monkeypatch.setenv("QUANT_LAB_DATABASE_PATH", str(database_path))
    initialize_calls = 0
    original_initialize = SQLiteMarketDataStore._initialize

    def count_initialize(store: SQLiteMarketDataStore) -> None:
        nonlocal initialize_calls
        initialize_calls += 1
        original_initialize(store)

    monkeypatch.setattr(SQLiteMarketDataStore, "_initialize", count_initialize)

    async def exercise_requests() -> None:
        async with app.router.lifespan_context(app):
            assert initialize_calls == 1
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://test"
            ) as client:
                assert (await client.get("/data/instruments")).status_code == 200
                assert (
                    await client.get("/data/candles?symbol=TEST")
                ).status_code == 200
            assert initialize_calls == 1

            store = app.state.market_data_store
            instrument_id = store.save_instrument(
                Instrument(symbol="TEST", provider_symbol="TEST")
            )
            insert = """INSERT INTO candles
                (instrument_id, symbol, interval, session_date, open, high, low, close,
                 volume, source, price_basis)
                VALUES (?, 'TEST', '1d', '2026-01-02', 10, 12, 9, 11,
                        100, 'test', 'adjusted')"""
            with sqlite3.connect(database_path) as connection:
                connection.execute(insert, (instrument_id,))
            with sqlite3.connect(database_path) as connection:
                with pytest.raises(sqlite3.IntegrityError):
                    connection.execute(insert, (instrument_id,))
            assert initialize_calls == 1

        assert not hasattr(app.state, "market_data_store")

    asyncio.run(exercise_requests())


def test_import_is_explicit_idempotent_and_retrievable(data_client) -> None:
    payload = {
        "symbol": "TEST",
        "exchange": "NYQ",
        "currency": "USD",
        "start": "2026-01-01",
        "end": "2026-01-05",
    }

    first = request("POST", "/data/import", json=payload)
    second = request("POST", "/data/import", json=payload)

    assert first.status_code == 200
    assert first.json()["instrument_id"] > 0
    assert first.json()["provider_symbol"] == "TEST"
    assert first.json()["provider_parameters"] == {
        "provider_name": "stub",
        "provider_symbol": "TEST",
        "interval": "1d",
        "price_basis": "adjusted",
        "parameters": {"interval": "1d"},
    }
    assert first.json()["candles_received"] == 1
    assert first.json()["candles_inserted"] == 1
    assert first.json()["candles_updated"] == 0
    assert second.json()["candles_unchanged"] == 1
    assert second.json()["candles_inserted"] == 0
    assert second.json()["price_basis"] == "adjusted"
    assert data_client.calls == 2
    stored_instrument = request("GET", "/data/instruments").json()[0]
    instrument_id = stored_instrument["instrument_id"]
    assert stored_instrument["symbol"] == "TEST"
    assert (
        request("GET", f"/data/candles?instrument_id={instrument_id}").json()[0][
            "instrument_id"
        ]
        == instrument_id
    )
    assert (
        request("GET", f"/data/scanner?instrument_id={instrument_id}").json()[
            "instrument_id"
        ]
        == instrument_id
    )
    candles = request("GET", "/data/candles?symbol=TEST").json()
    assert len(candles) == 1
    assert candles[0]["session_date"] == "2026-01-02"
    assert candles[0]["price_basis"] == "adjusted"
    assert candles[0]["created_import_id"] == first.json()["import_id"]
    assert candles[0]["last_updated_import_id"] == first.json()["import_id"]
    assert request("GET", "/data/imports?symbol=TEST").json()[0]["import_id"] == 2
    coverage = request("GET", "/data/coverage")
    assert coverage.status_code == 200
    assert coverage.json()["instrument_count"] == 1
    assert coverage.json()["candle_count"] == 1
    assert coverage.json()["datasets"][0]["provider"] == "stub"


def test_import_rejects_unsupported_asset_before_provider_fetch(data_client) -> None:
    response = request(
        "POST",
        "/data/import",
        json={
            "symbol": "COIN",
            "asset_type": "crypto",
            "exchange": "CCC",
            "currency": "USD",
            "start": "2026-01-01",
            "end": "2026-01-05",
        },
    )

    assert response.status_code == 422
    assert "Only equities and ETFs" in response.json()["detail"]
    assert data_client.calls == 0
    assert data_client.store.list_instruments() == []


@pytest.mark.parametrize("exchange", [None, "LSE"])
def test_import_requires_recognized_us_exchange_metadata(data_client, exchange) -> None:
    response = request(
        "POST",
        "/data/import",
        json={
            "symbol": "TEST",
            "exchange": exchange,
            "currency": "USD",
            "start": "2026-01-01",
            "end": "2026-01-05",
        },
    )

    assert response.status_code == 422
    assert "recognized US listing venue" in response.json()["detail"]
    assert data_client.calls == 0
    assert data_client.store.list_instruments() == []


def test_coverage_endpoint_empty_database_has_valid_response(data_client) -> None:
    response = request("GET", "/data/coverage")

    assert response.status_code == 200
    assert response.json()["instrument_count"] == 0
    assert response.json()["candle_count"] == 0
    assert response.json()["datasets"] == []
    assert response.json()["instruments_without_data"] == []
    assert response.json()["checks"]


def test_coverage_endpoint_validates_real_dataset_response(data_client) -> None:
    store = data_client.store
    store.save_instrument(Instrument(symbol="TEST", provider_symbol="TEST"))
    store.save_candles(
        [
            Candle(
                symbol="TEST",
                interval="1d",
                price_basis=basis,
                session_date=date(2026, 1, 2),
                open=10,
                high=12,
                low=9,
                close=11,
                source="local-source",
            )
            for basis in ("adjusted", "unadjusted")
        ]
    )

    response = request("GET", "/data/coverage")

    assert response.status_code == 200
    body = response.json()
    assert body["instrument_count"] == 1
    assert body["candle_count"] == 2
    assert [dataset["price_basis"] for dataset in body["datasets"]] == [
        "adjusted",
        "unadjusted",
    ]
    assert [dataset["provider"] for dataset in body["datasets"]] == [
        "local-source",
        "local-source",
    ]


def test_import_accepts_maximum_ten_calendar_year_span() -> None:
    request_model = ImportRequest(symbol="TEST", start="2024-01-01", end="2033-12-31")
    leap_request = ImportRequest(symbol="TEST", start="2020-02-29", end="2030-02-27")

    assert request_model.end == date(2033, 12, 31)
    assert leap_request.end == date(2030, 2, 27)


def test_import_rejects_range_over_ten_years_before_provider(data_client) -> None:
    response = request(
        "POST",
        "/data/import",
        json={"symbol": "TEST", "start": "2024-01-01", "end": "2034-01-01"},
    )

    assert response.status_code == 422
    assert data_client.calls == 0


def test_import_rejects_leap_anniversary_day() -> None:
    with pytest.raises(ValueError, match="shorter than 10 years"):
        ImportRequest(symbol="TEST", start="2020-02-29", end="2030-02-28")


def test_adjusted_and_unadjusted_candles_are_read_separately(data_client) -> None:
    store = data_client.store
    store.save_instrument(Instrument(symbol="TEST", provider_symbol="TEST"))
    store.save_candles(
        [
            Candle(
                symbol="TEST",
                interval="1d",
                session_date=date(2026, 1, 2),
                open=10,
                high=12,
                low=9,
                close=11,
                volume=100,
                source="legacy",
                price_basis=PriceBasis.UNADJUSTED,
            ),
            Candle(
                symbol="TEST",
                interval="1d",
                session_date=date(2026, 1, 2),
                open=10,
                high=12,
                low=9,
                close=11,
                volume=100,
                source="stub",
                price_basis=PriceBasis.ADJUSTED,
            ),
        ]
    )

    adjusted = request("GET", "/data/candles?symbol=TEST").json()
    unadjusted = request(
        "GET", "/data/candles?symbol=TEST&price_basis=unadjusted"
    ).json()
    assert [item["price_basis"] for item in adjusted] == ["adjusted"]
    assert [item["price_basis"] for item in unadjusted] == ["unadjusted"]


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


def test_scanner_uses_selected_local_price_basis_and_returns_metadata(
    data_client,
) -> None:
    store = data_client.store
    store.save_instrument(Instrument(symbol="TEST", provider_symbol="TEST"))
    rows = []
    for index, close in enumerate([10, 11, 12, 13, 14]):
        rows.extend(
            [
                Candle(
                    symbol="TEST",
                    interval="1d",
                    session_date=date(2026, 1, index + 1),
                    open=close,
                    high=close,
                    low=close,
                    close=close,
                    source="local",
                    price_basis=PriceBasis.ADJUSTED,
                ),
                Candle(
                    symbol="TEST",
                    interval="1d",
                    session_date=date(2026, 1, index + 1),
                    open=close + 10,
                    high=close + 10,
                    low=close + 10,
                    close=close + 10,
                    source="local",
                    price_basis=PriceBasis.UNADJUSTED,
                ),
            ]
        )
    store.save_candles(rows)

    adjusted = request(
        "GET",
        "/data/scanner?symbol=TEST&sma_period=2&ema_period=2&rsi_period=2&macd_fast_period=1&macd_slow_period=2&macd_signal_period=2",
    )
    raw = request(
        "GET",
        "/data/scanner?symbol=TEST&price_basis=unadjusted&sma_period=2&include_ema=false&include_rsi=false&include_macd=false",
    )

    assert adjusted.status_code == raw.status_code == 200
    body = adjusted.json()
    assert [row["date"] for row in body["rows"]] == sorted(
        (row["date"] for row in body["rows"]), reverse=True
    )
    by_date = {row["date"]: row for row in body["rows"]}
    assert by_date["2026-01-02"]["sma"] == 10.5
    assert by_date["2026-01-03"]["ema"] == 11.5
    assert by_date["2026-01-03"]["rsi"] == 100
    assert by_date["2026-01-01"]["macd"] is None
    assert by_date["2026-01-01"]["availability"]["sma"] == "warm_up"
    assert by_date["2026-01-02"]["availability"]["sma"] == "available"
    assert by_date["2026-01-02"]["availability"]["macd_signal"] == "warm_up"
    assert by_date["2026-01-04"]["availability"]["macd_signal"] == "available"
    assert body["conventions"]["ema"].startswith("SMA seed")
    raw_by_date = {row["date"]: row for row in raw.json()["rows"]}
    assert raw_by_date["2026-01-02"]["sma"] == 20.5
    assert raw_by_date["2026-01-02"]["ema"] is None


def test_scanner_filters_after_indicator_calculation_and_clamps_page(
    data_client,
) -> None:
    store = data_client.store
    store.save_instrument(Instrument(symbol="PAGE", provider_symbol="PAGE"))
    store.save_candles(
        [
            Candle(
                symbol="PAGE",
                interval="1d",
                session_date=date(2026, 1, day),
                open=close,
                high=close,
                low=close,
                close=close,
                source="local",
                price_basis=PriceBasis.ADJUSTED,
            )
            for day, close in enumerate((10, 11, 12, 13, 14), start=1)
        ]
    )

    response = request(
        "GET",
        "/data/scanner?symbol=PAGE&start=2026-01-03&end=2026-01-05"
        "&sma_period=2&include_ema=false&include_rsi=false&include_macd=false"
        "&page=99&page_size=1",
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total_rows"] == 3
    assert body["page"] == 3
    assert [row["date"] for row in body["rows"]] == ["2026-01-03"]
    assert body["rows"][0]["sma"] == 11.5


@pytest.mark.parametrize("direction", ["asc", "desc"])
def test_scanner_indicator_sort_keeps_nulls_last_and_ties_deterministic(
    data_client, direction
) -> None:
    store = data_client.store
    store.save_instrument(Instrument(symbol="SORT", provider_symbol="SORT"))
    closes = (10, 12, 12, 10)
    store.save_candles(
        [
            Candle(
                symbol="SORT",
                interval="1d",
                session_date=date(2026, 1, day),
                open=close,
                high=close,
                low=close,
                close=close,
                source="local",
                price_basis=PriceBasis.ADJUSTED,
            )
            for day, close in enumerate(closes, start=1)
        ]
    )

    response = request(
        "GET",
        f"/data/scanner?symbol=SORT&sma_period=2&include_ema=false"
        f"&include_rsi=false&include_macd=false&sort_by=sma"
        f"&sort_direction={direction}",
    )

    assert response.status_code == 200
    rows = response.json()["rows"]
    assert rows[-1]["sma"] is None
    non_null = rows[:-1]
    values = [row["sma"] for row in non_null]
    assert values == sorted(values, reverse=direction == "desc")
    tied_dates = [row["date"] for row in non_null if row["sma"] == 11]
    assert tied_dates == sorted(tied_dates)


@pytest.mark.parametrize("direction", ["asc", "desc"])
def test_scanner_calculation_errors_remain_nulls_at_end(
    data_client, monkeypatch, direction
):
    store = data_client.store
    store.save_instrument(Instrument(symbol="GAP_SORT", provider_symbol="GAP_SORT"))
    store.save_candles(
        [
            Candle(
                symbol="GAP_SORT",
                interval="1d",
                session_date=date(2026, 1, day),
                open=10 + day,
                high=10 + day,
                low=10 + day,
                close=10 + day,
                source="local",
                price_basis=PriceBasis.ADJUSTED,
            )
            for day in (1, 2, 3)
        ]
    )
    monkeypatch.setattr(
        "backend.api.routes.scanner.sma", lambda closes, period: [None] * len(closes)
    )

    response = request(
        "GET",
        f"/data/scanner?symbol=GAP_SORT&sma_period=2&include_ema=false"
        f"&include_rsi=false&include_macd=false&sort_by=sma"
        f"&sort_direction={direction}",
    )

    assert response.status_code == 200
    rows = response.json()["rows"]
    assert all(row["sma"] is None for row in rows)
    assert [row["availability"]["sma"] for row in rows] == [
        "warm_up",
        "calculation_error",
        "calculation_error",
    ]
    assert [row["date"] for row in rows] == sorted(row["date"] for row in rows)


def test_scanner_reports_invalid_stored_candles_as_data_error(data_client) -> None:
    store = data_client.store
    store.save_instrument(Instrument(symbol="BAD", provider_symbol="BAD"))
    store.save_candles(
        [
            Candle(
                symbol="BAD",
                interval="1d",
                session_date=date(2026, 1, 2),
                open=10,
                high=12,
                low=9,
                close=11,
                source="local",
                price_basis=PriceBasis.ADJUSTED,
            )
        ]
    )
    with sqlite3.connect(store.path) as connection:
        connection.execute("UPDATE candles SET close = -1 WHERE symbol = 'BAD'")

    response = request("GET", "/data/scanner?symbol=BAD")

    assert response.status_code == 500
    assert "Stored candle data failed validation" in response.json()["detail"]


def test_scanner_marks_unexpected_post_warmup_gaps_as_calculation_errors(
    data_client, monkeypatch
) -> None:
    store = data_client.store
    store.save_instrument(Instrument(symbol="GAP", provider_symbol="GAP"))
    store.save_candles(
        [
            Candle(
                symbol="GAP",
                interval="1d",
                session_date=date(2026, 1, day),
                open=10 + day,
                high=10 + day,
                low=10 + day,
                close=10 + day,
                source="local",
                price_basis=PriceBasis.ADJUSTED,
            )
            for day in (1, 2, 3)
        ]
    )
    monkeypatch.setattr(
        "backend.api.routes.scanner.sma", lambda closes, period: [None] * len(closes)
    )

    response = request(
        "GET",
        "/data/scanner?symbol=GAP&sma_period=2&include_ema=false&include_rsi=false&include_macd=false",
    )

    assert response.status_code == 200
    statuses = [row["availability"]["sma"] for row in response.json()["rows"]]
    assert statuses == ["calculation_error", "calculation_error", "warm_up"]


def test_scanner_validates_parameters_and_unknown_instrument(data_client) -> None:
    data_client.store.save_instrument(Instrument(symbol="X", provider_symbol="X"))
    assert request("GET", "/data/scanner?symbol=MISSING").status_code == 404
    assert request("GET", "/data/scanner?symbol=X&sma_period=0").status_code == 422
    assert (
        request("GET", "/data/scanner?symbol=X&macd_fast_period=26").status_code == 422
    )


def test_symbol_alias_is_ambiguous_but_instrument_id_is_unambiguous(
    data_client,
) -> None:
    first_id = data_client.store.save_instrument(
        Instrument(
            symbol="DUPE",
            provider_symbol="DUPE.NMS",
            exchange="NMS",
            currency="USD",
        )
    )
    second_id = data_client.store.save_instrument(
        Instrument(
            symbol="DUPE",
            provider_symbol="DUPE.NYQ",
            exchange="NYQ",
            currency="USD",
        )
    )

    assert request("GET", "/data/candles?symbol=DUPE").status_code == 409
    assert request("GET", "/data/scanner?symbol=DUPE").status_code == 409
    assert request("GET", f"/data/candles?instrument_id={first_id}").status_code == 200
    first = next(
        item
        for item in request("GET", "/data/instruments").json()
        if item["instrument_id"] == first_id
    )
    assert first["symbol"] == "DUPE"
    assert (
        request("GET", f"/data/scanner?instrument_id={second_id}").json()[
            "instrument_id"
        ]
        == second_id
    )


def test_ambiguous_symbol_import_is_rejected_before_provider_fetch(data_client) -> None:
    data_client.store.save_instrument(
        Instrument(
            symbol="DUPE",
            provider_symbol="DUPE.NMS",
            exchange="NMS",
            currency="USD",
        )
    )
    data_client.store.save_instrument(
        Instrument(
            symbol="DUPE",
            provider_symbol="DUPE.NYQ",
            exchange="NYQ",
            currency="USD",
        )
    )

    response = request(
        "POST",
        "/data/import",
        json={"symbol": "DUPE", "start": "2026-01-01", "end": "2026-01-05"},
    )

    assert response.status_code == 409
    assert "instrument_id" in response.json()["detail"]
    assert data_client.calls == 0


def test_distinct_provider_listing_can_share_display_symbol(data_client) -> None:
    original_id = data_client.store.save_instrument(
        Instrument(
            symbol="DUPE",
            provider_symbol="SHARED",
            exchange="NYQ",
            currency="USD",
        )
    )
    response = request(
        "POST",
        "/data/import",
        json={
            "symbol": "DUPE",
            "provider_symbol": "SHARED",
            "exchange": "NYQ",
            "currency": "USD",
            "start": "2026-01-01",
            "end": "2026-01-05",
        },
    )

    assert response.status_code == 200
    assert response.json()["instrument_id"] == original_id
    second_listing = request(
        "POST",
        "/data/import",
        json={
            "symbol": "DUPE",
            "provider_symbol": "SHARED",
            "exchange": "NMS",
            "currency": "USD",
            "start": "2026-01-01",
            "end": "2026-01-05",
        },
    )
    assert second_listing.status_code == 200
    new_id = second_listing.json()["instrument_id"]
    assert new_id != original_id
    assert {
        item["instrument_id"] for item in request("GET", "/data/instruments").json()
    } == {original_id, new_id}
    ambiguous_mapping = request(
        "POST",
        "/data/import",
        json={
            "symbol": "DUPE",
            "provider_symbol": "SHARED",
            "start": "2026-01-01",
            "end": "2026-01-05",
        },
    )
    assert ambiguous_mapping.status_code == 409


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
            "exchange": "NYQ",
            "currency": "USD",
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
                        "exchange": "NYQ",
                        "currency": "USD",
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
