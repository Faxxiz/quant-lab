import sqlite3
from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from backend.data.models import Candle, CandleInterval, Instrument, PriceBasis
from backend.data.storage import SQLiteMarketDataStore


def test_store_upserts_candles_and_reads_them_in_order(tmp_path) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    instrument = Instrument(symbol="TEST", provider_symbol="TEST")
    store.save_instrument(instrument)
    first = Candle(
        symbol="TEST",
        interval=CandleInterval.DAILY,
        session_date=date(2026, 1, 2),
        open=10,
        high=12,
        low=9,
        close=11,
        volume=100,
        source="test-provider",
    )
    updated = first.model_copy(update={"close": 11.5})
    second = first.model_copy(update={"session_date": date(2026, 1, 5)})

    assert store.save_candles([second, first]) == 2
    assert store.save_candles([updated]) == 1

    candles = store.get_candles(
        "TEST", CandleInterval.DAILY, price_basis=PriceBasis.UNADJUSTED
    )
    assert [item.session_date for item in candles] == [
        date(2026, 1, 2),
        date(2026, 1, 5),
    ]
    assert candles[0].close == 11.5


def test_store_filters_date_range_and_lists_instruments(tmp_path) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    store.save_instrument(Instrument(symbol="TEST", provider_symbol="TEST"))
    for day in (1, 2, 5):
        store.save_candles(
            [
                Candle(
                    symbol="TEST",
                    interval=CandleInterval.DAILY,
                    session_date=date(2026, 1, day),
                    open=10,
                    high=12,
                    low=9,
                    close=11,
                    volume=100,
                    source="test-provider",
                )
            ]
        )

    result = store.get_candles(
        "TEST",
        CandleInterval.DAILY,
        start=date(2026, 1, 2),
        end=date(2026, 1, 4),
        price_basis=PriceBasis.UNADJUSTED,
    )
    assert [candle.session_date for candle in result] == [date(2026, 1, 2)]
    assert store.list_instruments() == [
        Instrument(symbol="TEST", provider_symbol="TEST")
    ]


def test_store_round_trips_intraday_utc_timestamps(tmp_path) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    store.save_instrument(Instrument(symbol="TEST", provider_symbol="TEST"))
    candle = Candle(
        symbol="TEST",
        interval=CandleInterval.MINUTE_5,
        timestamp_utc=datetime(2026, 1, 2, 8, 0, tzinfo=timezone(timedelta(hours=1))),
        open=10,
        high=12,
        low=9,
        close=11,
        volume=3,
        source="test-provider",
    )
    store.save_candles([candle])

    retrieved = store.get_candles(
        "TEST", CandleInterval.MINUTE_5, price_basis=PriceBasis.UNADJUSTED
    )

    assert len(retrieved) == 1
    assert retrieved[0].timestamp_utc == datetime(2026, 1, 2, 7, tzinfo=UTC)
    assert retrieved[0].session_date is None


def test_import_persists_provenance_and_basis_scoped_counts(tmp_path) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    instrument = Instrument(symbol="TEST", provider_symbol="TEST")
    unadjusted = Candle(
        symbol="TEST",
        interval=CandleInterval.DAILY,
        session_date=date(2026, 1, 2),
        open=10,
        high=12,
        low=9,
        close=11,
        volume=100,
        source="legacy",
        price_basis=PriceBasis.UNADJUSTED,
    )
    adjusted = unadjusted.model_copy(
        update={"source": "yfinance", "price_basis": PriceBasis.ADJUSTED}
    )
    store.save_instrument(instrument)
    store.save_candles([unadjusted])
    timestamp = datetime(2026, 2, 1, tzinfo=UTC)

    first = store.save_import(
        instrument,
        [adjusted],
        requested_start=date(2026, 1, 1),
        requested_end=date(2026, 1, 31),
        source="yfinance",
        price_basis=PriceBasis.ADJUSTED,
        imported_at=timestamp,
    )
    repeat = store.save_import(
        instrument,
        [adjusted],
        requested_start=date(2026, 1, 1),
        requested_end=date(2026, 1, 31),
        source="yfinance",
        price_basis=PriceBasis.ADJUSTED,
        imported_at=timestamp,
    )

    assert (first.candles_inserted, first.candles_updated, first.candles_unchanged) == (
        1,
        0,
        0,
    )
    assert (
        repeat.candles_inserted,
        repeat.candles_updated,
        repeat.candles_unchanged,
    ) == (
        0,
        0,
        1,
    )
    assert store.get_candles("TEST", CandleInterval.DAILY) == [adjusted]
    assert store.get_candles(
        "TEST", CandleInterval.DAILY, price_basis=PriceBasis.UNADJUSTED
    ) == [unadjusted]
    assert store.get_imports("TEST")[0] == repeat


def test_import_updates_only_the_selected_basis_key(tmp_path) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    instrument = Instrument(symbol="TEST", provider_symbol="TEST")
    original = Candle(
        symbol="TEST",
        interval=CandleInterval.DAILY,
        session_date=date(2026, 1, 2),
        open=10,
        high=12,
        low=9,
        close=11,
        volume=100,
        source="yfinance",
        price_basis=PriceBasis.ADJUSTED,
    )
    store.save_instrument(instrument)
    store.save_candles([original])
    changed = original.model_copy(update={"close": 11.5, "high": 12.5})
    record = store.save_import(
        instrument,
        [changed],
        requested_start=date(2026, 1, 1),
        requested_end=date(2026, 1, 5),
        source="yfinance",
        price_basis=PriceBasis.ADJUSTED,
    )

    assert record.candles_updated == 1
    assert record.candles_inserted == record.candles_unchanged == 0
    assert store.get_candles("TEST", CandleInterval.DAILY)[0].close == 11.5


def test_save_import_rolls_back_instrument_candles_and_provenance(tmp_path) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    invalid_candle = Candle(
        symbol="MISSING",
        interval=CandleInterval.DAILY,
        session_date=date(2026, 1, 2),
        open=10,
        high=12,
        low=9,
        close=11,
        volume=100,
        source="yfinance",
        price_basis=PriceBasis.ADJUSTED,
    )

    with pytest.raises(sqlite3.IntegrityError):
        store.save_import(
            Instrument(symbol="TEST", provider_symbol="TEST"),
            [invalid_candle],
            requested_start=date(2026, 1, 1),
            requested_end=date(2026, 1, 5),
            source="yfinance",
            price_basis=PriceBasis.ADJUSTED,
        )

    assert store.list_instruments() == []
    assert store.get_imports() == []


def test_basis_mismatch_rejects_import_without_persisting_anything(tmp_path) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    unadjusted = Candle(
        symbol="TEST",
        interval=CandleInterval.DAILY,
        session_date=date(2026, 1, 2),
        open=10,
        high=12,
        low=9,
        close=11,
        volume=100,
        source="test-provider",
        price_basis=PriceBasis.UNADJUSTED,
    )

    with pytest.raises(ValueError, match="match the declared price basis"):
        store.save_import(
            Instrument(symbol="TEST", provider_symbol="TEST"),
            [unadjusted],
            requested_start=date(2026, 1, 1),
            requested_end=date(2026, 1, 5),
            source="test-provider",
            price_basis=PriceBasis.ADJUSTED,
        )

    assert store.list_instruments() == []
    assert (
        store.get_candles(
            "TEST", CandleInterval.DAILY, price_basis=PriceBasis.UNADJUSTED
        )
        == []
    )
    assert store.get_imports() == []


def test_migration_preserves_existing_candles_as_unadjusted(tmp_path) -> None:
    path = tmp_path / "legacy.sqlite"
    with sqlite3.connect(path) as connection:
        connection.executescript(
            """
            CREATE TABLE instruments (
                symbol TEXT PRIMARY KEY, name TEXT, asset_type TEXT NOT NULL,
                exchange TEXT, currency TEXT, provider_symbol TEXT NOT NULL
            );
            CREATE TABLE candles (
                id INTEGER PRIMARY KEY,
                symbol TEXT NOT NULL REFERENCES instruments(symbol),
                interval TEXT NOT NULL,
                session_date TEXT,
                timestamp_utc TEXT,
                open REAL NOT NULL,
                high REAL NOT NULL,
                low REAL NOT NULL,
                close REAL NOT NULL,
                volume REAL,
                source TEXT NOT NULL,
                CHECK (
                    (interval = '1d' AND session_date IS NOT NULL
                     AND timestamp_utc IS NULL)
                    OR (interval != '1d' AND session_date IS NULL
                        AND timestamp_utc IS NOT NULL)
                )
            );
            CREATE UNIQUE INDEX uq_daily_candle
                ON candles(symbol, interval, session_date)
                WHERE session_date IS NOT NULL;
            INSERT INTO instruments VALUES ('OLD', NULL, 'stock', NULL, NULL, 'OLD');
            INSERT INTO candles VALUES
                (1, 'OLD', '1d', '2020-01-02', NULL, 10, 12, 9, 11, 100, 'yfinance');
            """
        )

    store = SQLiteMarketDataStore(path)
    existing = store.get_candles(
        "OLD", CandleInterval.DAILY, price_basis=PriceBasis.UNADJUSTED
    )
    assert len(existing) == 1
    assert existing[0].close == 11
    assert existing[0].price_basis == PriceBasis.UNADJUSTED
    adjusted = existing[0].model_copy(
        update={"close": 10.5, "price_basis": PriceBasis.ADJUSTED}
    )
    store.save_candles([adjusted])
    assert len(store.get_candles("OLD", CandleInterval.DAILY)) == 1
    assert (
        len(
            store.get_candles(
                "OLD", CandleInterval.DAILY, price_basis=PriceBasis.UNADJUSTED
            )
        )
        == 1
    )

    SQLiteMarketDataStore(path)
    assert store.get_candles("OLD", CandleInterval.DAILY) == [adjusted]
    assert store.get_candles(
        "OLD", CandleInterval.DAILY, price_basis=PriceBasis.UNADJUSTED
    ) == [existing[0]]
