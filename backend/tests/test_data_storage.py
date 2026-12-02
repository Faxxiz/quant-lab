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


def test_coverage_reports_empty_instruments_and_dataset_summaries(tmp_path) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    store.save_instrument(Instrument(symbol="EMPTY", provider_symbol="EMPTY"))
    instrument = Instrument(symbol="TEST", name="Test Co", provider_symbol="TEST")
    store.save_instrument(instrument)
    candles = [
        Candle(
            symbol="TEST",
            interval="1d",
            session_date=date(2026, 1, day),
            open=10,
            high=12,
            low=9,
            close=11,
            volume=10,
            source="legacy",
            price_basis=PriceBasis.UNADJUSTED,
        )
        for day in (2, 5)
    ]
    store.save_candles(candles)
    imported = candles[0].model_copy(
        update={"price_basis": PriceBasis.ADJUSTED, "source": "provider"}
    )
    store.save_import(
        instrument,
        [imported],
        requested_start=date(2026, 1, 1),
        requested_end=date(2026, 1, 31),
        source="provider",
        price_basis=PriceBasis.ADJUSTED,
        imported_at=datetime(2026, 2, 1, tzinfo=UTC),
    )

    result = store.get_coverage()

    assert result.instrument_count == 1
    assert result.candle_count == 3
    assert [item.symbol for item in result.instruments_without_data] == ["EMPTY"]
    assert len(result.datasets) == 2
    unadjusted = next(
        item for item in result.datasets if item.price_basis == PriceBasis.UNADJUSTED
    )
    adjusted = next(
        item for item in result.datasets if item.price_basis == PriceBasis.ADJUSTED
    )
    assert (unadjusted.first_date, unadjusted.last_date, unadjusted.candle_count) == (
        "2026-01-02",
        "2026-01-05",
        2,
    )
    assert unadjusted.provider == "legacy"
    assert unadjusted.latest_imported_at is None
    assert adjusted.provider == "provider"
    assert adjusted.latest_imported_at == datetime(2026, 2, 1, tzinfo=UTC)
    assert not unadjusted.issues


def test_coverage_reports_quality_issues_and_intraday_interval(tmp_path) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    store.save_instrument(Instrument(symbol="TEST", provider_symbol="TEST"))
    candle = Candle(
        symbol="TEST",
        interval=CandleInterval.MINUTE_5,
        timestamp_utc=datetime(2026, 1, 2, tzinfo=UTC),
        open=10,
        high=12,
        low=9,
        close=11,
        volume=1,
        source="test",
    )
    store.save_candles([candle])
    with sqlite3.connect(store.path) as connection:
        connection.execute(
            "UPDATE candles SET high = 8, volume = -1 WHERE symbol = 'TEST'"
        )

    result = store.get_coverage()
    dataset = result.datasets[0]
    assert dataset.interval == CandleInterval.MINUTE_5
    assert dataset.first_date == dataset.last_date == "2026-01-02T00:00:00+00:00"
    assert {issue.code: issue.count for issue in dataset.issues} == {
        "high_below_close": 1,
        "high_below_low": 1,
        "high_below_open": 1,
        "negative_volume": 1,
    }
    assert (
        next(
            check for check in result.checks if check.code == "duplicate_identity"
        ).status
        == "enforced_by_database_unique_indexes"
    )


def test_coverage_aggregates_multiple_symbols_intervals_and_sorts_datasets(
    tmp_path,
) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    for symbol in ("ZZZ", "AAA"):
        store.save_instrument(Instrument(symbol=symbol, provider_symbol=symbol))
    store.save_candles(
        [
            Candle(
                symbol="ZZZ",
                interval=CandleInterval.MINUTE_5,
                timestamp_utc=datetime(2026, 1, 2, 9, tzinfo=UTC),
                open=10,
                high=12,
                low=9,
                close=11,
                source="test",
            ),
            Candle(
                symbol="AAA",
                interval=CandleInterval.DAILY,
                session_date=date(2026, 1, 5),
                open=10,
                high=12,
                low=9,
                close=11,
                source="test",
            ),
            Candle(
                symbol="AAA",
                interval=CandleInterval.DAILY,
                session_date=date(2026, 1, 2),
                open=10,
                high=12,
                low=9,
                close=11,
                source="test",
            ),
        ]
    )

    result = store.get_coverage()

    assert result.instrument_count == 2
    assert result.candle_count == 3
    assert [
        (item.symbol, item.interval, item.price_basis) for item in result.datasets
    ] == [
        ("AAA", CandleInterval.DAILY, PriceBasis.UNADJUSTED),
        ("ZZZ", CandleInterval.MINUTE_5, PriceBasis.UNADJUSTED),
    ]
    daily = result.datasets[0]
    assert (daily.first_date, daily.last_date, daily.candle_count) == (
        "2026-01-02",
        "2026-01-05",
        2,
    )


def test_coverage_uses_latest_provenance_per_symbol_and_price_basis(tmp_path) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    for symbol in ("AAA", "BBB"):
        store.save_instrument(Instrument(symbol=symbol, provider_symbol=symbol))

    def candle(
        symbol: str,
        day: int,
        basis: PriceBasis,
        interval: CandleInterval = CandleInterval.DAILY,
    ) -> Candle:
        return Candle(
            symbol=symbol,
            interval=interval,
            price_basis=basis,
            session_date=date(2026, 1, day)
            if interval == CandleInterval.DAILY
            else None,
            timestamp_utc=(
                None
                if interval == CandleInterval.DAILY
                else datetime(2026, 1, day, tzinfo=UTC)
            ),
            open=10,
            high=12,
            low=9,
            close=11,
            source="candle-source",
        )

    first_time = datetime(2026, 2, 1, tzinfo=UTC)
    latest_time = datetime(2026, 2, 3, tzinfo=UTC)
    store.save_import(
        Instrument(symbol="AAA", provider_symbol="AAA"),
        [candle("AAA", 2, PriceBasis.ADJUSTED)],
        requested_start=date(2026, 1, 1),
        requested_end=date(2026, 1, 31),
        source="provider-old",
        price_basis=PriceBasis.ADJUSTED,
        imported_at=first_time,
    )
    store.save_import(
        Instrument(symbol="AAA", provider_symbol="AAA"),
        [candle("AAA", 5, PriceBasis.ADJUSTED)],
        requested_start=date(2026, 1, 1),
        requested_end=date(2026, 1, 31),
        source="provider-latest",
        price_basis=PriceBasis.ADJUSTED,
        imported_at=latest_time,
    )
    store.save_import(
        Instrument(symbol="AAA", provider_symbol="AAA"),
        [candle("AAA", 6, PriceBasis.ADJUSTED)],
        requested_start=date(2026, 1, 1),
        requested_end=date(2026, 1, 31),
        source="provider-latest-id",
        price_basis=PriceBasis.ADJUSTED,
        imported_at=latest_time,
    )
    store.save_import(
        Instrument(symbol="BBB", provider_symbol="BBB"),
        [candle("BBB", 2, PriceBasis.UNADJUSTED)],
        requested_start=date(2026, 1, 1),
        requested_end=date(2026, 1, 31),
        source="other-symbol-provider",
        price_basis=PriceBasis.UNADJUSTED,
        imported_at=latest_time + timedelta(days=1),
    )
    store.save_candles(
        [
            candle("AAA", 7, PriceBasis.UNADJUSTED),
            candle("AAA", 7, PriceBasis.ADJUSTED, CandleInterval.MINUTE_5),
        ]
    )

    result = store.get_coverage()
    datasets = {
        (item.symbol, item.interval, item.price_basis): item for item in result.datasets
    }

    assert (
        datasets[("AAA", CandleInterval.DAILY, PriceBasis.ADJUSTED)].provider
        == "provider-latest-id"
    )
    assert (
        datasets[("AAA", CandleInterval.DAILY, PriceBasis.ADJUSTED)].latest_imported_at
        == latest_time
    )
    assert (
        datasets[("BBB", CandleInterval.DAILY, PriceBasis.UNADJUSTED)].provider
        == "other-symbol-provider"
    )
    assert (
        datasets[("AAA", CandleInterval.DAILY, PriceBasis.UNADJUSTED)].provider
        == "candle-source"
    )
    assert (
        datasets[
            ("AAA", CandleInterval.DAILY, PriceBasis.UNADJUSTED)
        ].latest_imported_at
        is None
    )
    assert (
        datasets[("AAA", CandleInterval.MINUTE_5, PriceBasis.ADJUSTED)].provider
        == "candle-source"
    )
    assert (
        datasets[
            ("AAA", CandleInterval.MINUTE_5, PriceBasis.ADJUSTED)
        ].latest_imported_at
        is None
    )


def test_coverage_counts_independent_quality_problems_and_invalid_dates(
    tmp_path,
) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    store.save_instrument(Instrument(symbol="TEST", provider_symbol="TEST"))
    valid = [
        Candle(
            symbol="TEST",
            interval=CandleInterval.DAILY,
            session_date=date(2026, 1, day),
            open=10,
            high=12,
            low=9,
            close=11,
            volume=1,
            source="test",
        )
        for day in range(1, 11)
    ]
    store.save_candles(valid)
    with sqlite3.connect(store.path) as connection:
        connection.executemany(
            "UPDATE candles SET high = ?, open = ?, low = ?, close = ? "
            "WHERE session_date = ?",
            [
                (10, 11, 7, 8, "2026-01-01"),  # High below open.
                (10, 7, 6, 11, "2026-01-02"),  # High below close.
                (13, 10, 11, 12, "2026-01-03"),  # Low above open.
                (13, 12, 11, 10, "2026-01-04"),  # Low above close.
                (8, 10, 9, 7, "2026-01-05"),  # High below low.
                (12, -1, -2, 11, "2026-01-06"),  # Negative price.
                (12, 0, -1, 11, "2026-01-07"),  # Zero price.
                (12, float("inf"), 9, 11, "2026-01-08"),  # Non-finite price.
                (12, 10, 9, 11, "2026-01-09"),
            ],
        )
        connection.execute(
            "UPDATE candles SET volume = -1 WHERE session_date = '2026-01-08'"
        )
        connection.execute(
            "UPDATE candles SET volume = ? WHERE session_date = '2026-01-07'",
            (float("inf"),),
        )
        connection.execute(
            "UPDATE candles SET session_date = '2026-02-31' "
            "WHERE session_date = '2026-01-09'"
        )
        connection.execute("PRAGMA ignore_check_constraints = ON")
        connection.execute(
            "UPDATE candles SET session_date = NULL WHERE session_date = '2026-01-10'"
        )

    dataset = store.get_coverage().datasets[0]
    issues = {issue.code: issue.count for issue in dataset.issues}

    assert issues == {
        "high_below_close": 1,
        "high_below_low": 1,
        "high_below_open": 2,
        "low_above_close": 2,
        "low_above_open": 1,
        "negative_volume": 1,
        "non_finite_price": 1,
        "non_finite_volume": 1,
        "non_positive_price": 2,
        "invalid_timestamp": 1,
        "missing_timestamp": 1,
    }
    assert dataset.first_date == "2026-01-01"
    assert dataset.last_date == "2026-01-08"


def test_coverage_canonicalizes_intraday_timestamp_ranges_and_checks_identity(
    tmp_path,
) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    store.save_instrument(Instrument(symbol="TEST", provider_symbol="TEST"))
    store.save_candles(
        [
            Candle(
                symbol="TEST",
                interval=CandleInterval.MINUTE_5,
                timestamp_utc=datetime(
                    2026, 1, 2, 8, tzinfo=timezone(timedelta(hours=1))
                ),
                open=10,
                high=12,
                low=9,
                close=11,
                source="test",
            ),
            Candle(
                symbol="TEST",
                interval=CandleInterval.MINUTE_5,
                timestamp_utc=datetime(2026, 1, 2, 8, 5, tzinfo=UTC),
                open=10,
                high=12,
                low=9,
                close=11,
                source="test",
            ),
        ]
    )
    with sqlite3.connect(store.path) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """INSERT INTO candles
                   (symbol, interval, timestamp_utc, open, high, low, close,
                    source, price_basis)
                   VALUES ('TEST', '5m', '2026-01-02T07:00:00+00:00',
                           10, 12, 9, 11, 'test', 'unadjusted')"""
            )
    with sqlite3.connect(store.path) as connection:
        cursor = connection.execute(
            "UPDATE candles SET timestamp_utc = '2026-01-02T07:05:00' "
            "WHERE timestamp_utc = '2026-01-02T08:05:00+00:00'"
        )
        assert cursor.rowcount == 1
        connection.execute("PRAGMA ignore_check_constraints = ON")
        connection.execute(
            "UPDATE candles SET session_date = '2026-01-02' "
            "WHERE timestamp_utc = '2026-01-02T07:05:00'"
        )

    dataset = store.get_coverage().datasets[0]
    assert dataset.first_date == "2026-01-02T07:00:00+00:00"
    assert dataset.last_date == "2026-01-02T07:00:00+00:00"
    assert {issue.code: issue.count for issue in dataset.issues} == {
        "invalid_timestamp": 2
    }


def test_missing_volume_is_allowed_but_missing_ohlc_is_database_rejected(
    tmp_path,
) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    store.save_instrument(Instrument(symbol="TEST", provider_symbol="TEST"))
    candle = Candle(
        symbol="TEST",
        interval=CandleInterval.DAILY,
        session_date=date(2026, 1, 2),
        open=10,
        high=12,
        low=9,
        close=11,
        volume=None,
        source="test",
    )
    store.save_candles([candle])

    assert store.get_coverage().datasets[0].issues == []
    with sqlite3.connect(store.path) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE candles SET open = NULL WHERE symbol = 'TEST'")
