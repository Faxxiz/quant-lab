import sqlite3
from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from backend.data.models import (
    Candle,
    CandleInterval,
    Instrument,
    PriceBasis,
    ProviderIdentifier,
)
from backend.data.storage import InstrumentIdentityError, SQLiteMarketDataStore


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
    stored = store.list_instruments()
    assert len(stored) == 1
    assert stored[0].instrument_id == 1
    assert stored[0].symbol == "TEST"


def test_provider_mapping_uniqueness_handles_missing_exchange_explicitly(
    tmp_path,
) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    identifier = ProviderIdentifier(
        provider_name="provider-a",
        provider_symbol="SHARED",
        exchange_identifier=None,
    )
    first_id = store.save_instrument(
        Instrument(
            symbol="ONE",
            provider_symbol="SHARED",
            provider_identifiers=[identifier],
        )
    )

    with pytest.raises(InstrumentIdentityError, match="already assigned"):
        store.save_instrument(
            Instrument(
                symbol="TWO",
                provider_symbol="SHARED",
                provider_identifiers=[identifier],
            )
        )

    xnas_id = store.save_instrument(
        Instrument(
            symbol="THREE",
            provider_symbol="SHARED",
            exchange="XNAS",
            provider_identifiers=[
                identifier.model_copy(update={"exchange_identifier": "XNAS"})
            ],
        )
    )
    assert first_id != xnas_id
    with sqlite3.connect(store.path) as connection:
        keys = connection.execute(
            "SELECT exchange_key FROM provider_instrument_keys ORDER BY exchange_key"
        ).fetchall()
    assert keys == [("",), ("XNAS",)]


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
    stored_adjusted = store.get_candles("TEST", CandleInterval.DAILY)
    assert len(stored_adjusted) == 1
    assert stored_adjusted[0].model_dump(
        exclude={"instrument_id", "created_import_id", "last_updated_import_id"}
    ) == adjusted.model_dump(
        exclude={"instrument_id", "created_import_id", "last_updated_import_id"}
    )
    assert stored_adjusted[0].created_import_id == first.import_id
    assert stored_adjusted[0].last_updated_import_id == first.import_id
    stored_unadjusted = store.get_candles(
        "TEST", CandleInterval.DAILY, price_basis=PriceBasis.UNADJUSTED
    )
    assert len(stored_unadjusted) == 1
    assert stored_unadjusted[0].instrument_id == stored_adjusted[0].instrument_id
    assert stored_unadjusted[0].created_import_id is None
    assert stored_unadjusted[0].last_updated_import_id is None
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


def test_import_provenance_tracks_creator_and_latest_changed_import(tmp_path) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    instrument = Instrument(symbol="TEST", provider_symbol="TEST")
    first_candle = Candle(
        symbol="TEST",
        interval=CandleInterval.DAILY,
        session_date=date(2026, 1, 2),
        open=10,
        high=12,
        low=9,
        close=11,
        volume=100,
        source="provider-a",
        price_basis=PriceBasis.ADJUSTED,
    )
    kwargs = {
        "requested_start": date(2026, 1, 1),
        "requested_end": date(2026, 1, 5),
        "price_basis": PriceBasis.ADJUSTED,
    }
    first = store.save_import(
        instrument,
        [first_candle],
        source="provider-a",
        provider_parameters={"auto_adjust": True, "actions": False},
        **kwargs,
    )
    unchanged = store.save_import(
        instrument, [first_candle], source="provider-a", **kwargs
    )
    source_changed = first_candle.model_copy(update={"source": "provider-b"})
    updated = store.save_import(
        instrument, [source_changed], source="provider-b", **kwargs
    )

    assert first.candles_inserted == 1
    assert unchanged.candles_unchanged == 1
    assert updated.candles_updated == 1
    candle = store.get_candles("TEST", CandleInterval.DAILY)[0]
    assert candle.created_import_id == first.import_id
    assert candle.last_updated_import_id == updated.import_id
    assert store.get_imports("TEST")[2].provider_parameters == {
        "auto_adjust": True,
        "actions": False,
    }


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

    with pytest.raises(ValueError, match="match the instrument"):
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


def test_failed_second_candle_rolls_back_run_first_candle_and_instrument(
    tmp_path,
) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    with sqlite3.connect(store.path) as connection:
        connection.execute(
            """CREATE TRIGGER reject_second_candle BEFORE INSERT ON candles
               WHEN NEW.session_date = '2026-01-03'
               BEGIN SELECT RAISE(ABORT, 'injected candle failure'); END"""
        )
    candles = [
        Candle(
            symbol="TEST",
            interval=CandleInterval.DAILY,
            session_date=date(2026, 1, day),
            open=10,
            high=12,
            low=9,
            close=11,
            source="provider",
            price_basis=PriceBasis.ADJUSTED,
        )
        for day in (2, 3)
    ]

    with pytest.raises(sqlite3.IntegrityError, match="injected candle failure"):
        store.save_import(
            Instrument(symbol="TEST", provider_symbol="TEST"),
            candles,
            requested_start=date(2026, 1, 1),
            requested_end=date(2026, 1, 5),
            source="provider",
            price_basis=PriceBasis.ADJUSTED,
        )

    assert store.list_instruments() == []
    assert store.get_imports() == []
    with sqlite3.connect(store.path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM candles").fetchone()[0] == 0
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM provider_instrument_keys"
            ).fetchone()[0]
            == 0
        )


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
    instrument_id = store.list_instruments()[0].instrument_id
    assert instrument_id == 1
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
    assert store.get_candles("OLD", CandleInterval.DAILY)[0].close == adjusted.close
    assert store.get_candles(
        "OLD", CandleInterval.DAILY, price_basis=PriceBasis.UNADJUSTED
    ) == [existing[0]]


def test_empty_database_gets_versioned_schema_and_migration_is_idempotent(
    tmp_path,
) -> None:
    path = tmp_path / "empty.sqlite"
    first = SQLiteMarketDataStore(path)
    first_id = first.save_instrument(Instrument(symbol="TEST", provider_symbol="TEST"))
    second = SQLiteMarketDataStore(path)
    assert first_id == second.list_instruments()[0].instrument_id
    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 6
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        agent_tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        assert {
            "autonomous_agent_state",
            "autonomous_agent_events",
            "autonomous_agent_worker",
        } <= agent_tables


def test_migration_preserves_legacy_imports_and_unknown_candle_lineage(
    tmp_path,
) -> None:
    path = tmp_path / "legacy-with-imports.sqlite"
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
                interval TEXT NOT NULL, session_date TEXT, timestamp_utc TEXT,
                open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL,
                close REAL NOT NULL, volume REAL, source TEXT NOT NULL,
                price_basis TEXT NOT NULL DEFAULT 'unadjusted'
            );
            CREATE TABLE import_runs (
                import_id INTEGER PRIMARY KEY,
                symbol TEXT NOT NULL REFERENCES instruments(symbol),
                interval TEXT NOT NULL, requested_start TEXT NOT NULL,
                requested_end TEXT NOT NULL, candles_received INTEGER NOT NULL,
                candles_inserted INTEGER NOT NULL, candles_updated INTEGER NOT NULL,
                candles_unchanged INTEGER NOT NULL, source TEXT NOT NULL,
                price_basis TEXT NOT NULL, imported_at TEXT NOT NULL
            );
            INSERT INTO instruments VALUES
                ('TEST', 'Test', 'stock', 'XNAS', 'USD', 'TEST.US');
            INSERT INTO candles VALUES
                (17, 'TEST', '1d', '2026-01-02', NULL, 10, 12, 9, 11, 100,
                 'yfinance', 'adjusted');
            INSERT INTO import_runs VALUES
                (41, 'TEST', '1d', '2026-01-01', '2026-01-05', 1, 1, 0, 0,
                 'yfinance', 'adjusted', '2026-01-06T00:00:00+00:00');
            """
        )

    store = SQLiteMarketDataStore(path)
    instrument = store.list_instruments()[0]
    candle = store.get_candles(instrument.instrument_id, CandleInterval.DAILY)[0]
    imported = store.get_imports(instrument_id=instrument.instrument_id)[0]
    assert instrument.instrument_id is not None
    assert instrument.provider_symbol == "TEST.US"
    assert candle.created_import_id is None
    assert candle.last_updated_import_id is None
    assert imported.import_id == 41
    assert imported.provider_symbol is None
    assert imported.provider_parameters is None
    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute("SELECT id FROM candles").fetchone()[0] == 17


def test_failed_migration_rolls_back_legacy_database(tmp_path) -> None:
    path = tmp_path / "broken-legacy.sqlite"
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE instruments (symbol TEXT PRIMARY KEY, "
            "asset_type TEXT NOT NULL)"
        )
        connection.execute("INSERT INTO instruments VALUES ('TEST', 'stock')")

    with pytest.raises(RuntimeError, match="missing required columns"):
        SQLiteMarketDataStore(path)

    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 0
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall() == [("instruments",)]
        assert connection.execute("SELECT * FROM instruments").fetchall() == [
            ("TEST", "stock")
        ]


def test_ambiguous_provider_mapping_aborts_and_rolls_back_migration(tmp_path) -> None:
    path = tmp_path / "ambiguous-legacy.sqlite"
    with sqlite3.connect(path) as connection:
        connection.executescript(
            """
            CREATE TABLE instruments (
                symbol TEXT PRIMARY KEY, name TEXT, asset_type TEXT NOT NULL,
                exchange TEXT, currency TEXT, provider_symbol TEXT NOT NULL
            );
            CREATE TABLE candles (
                id INTEGER PRIMARY KEY, symbol TEXT NOT NULL,
                interval TEXT NOT NULL, session_date TEXT, timestamp_utc TEXT,
                open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL,
                close REAL NOT NULL, volume REAL, source TEXT NOT NULL,
                price_basis TEXT NOT NULL DEFAULT 'unadjusted'
            );
            INSERT INTO instruments VALUES
                ('AAA', NULL, 'stock', NULL, NULL, 'SAME'),
                ('BBB', NULL, 'stock', NULL, NULL, 'SAME');
            INSERT INTO candles VALUES
                (1, 'AAA', '1d', '2026-01-02', NULL, 10, 12, 9, 11, 1,
                 'provider-a', 'adjusted'),
                (2, 'BBB', '1d', '2026-01-02', NULL, 10, 12, 9, 11, 1,
                 'provider-a', 'adjusted');
            """
        )

    with pytest.raises(ValueError, match="identity is ambiguous"):
        SQLiteMarketDataStore(path)

    with sqlite3.connect(path) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        assert tables == {"instruments", "candles"}
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 0
        assert connection.execute(
            "SELECT symbol FROM instruments ORDER BY symbol"
        ).fetchall() == [
            ("AAA",),
            ("BBB",),
        ]
        assert connection.execute(
            "SELECT id, symbol FROM candles ORDER BY id"
        ).fetchall() == [
            (1, "AAA"),
            (2, "BBB"),
        ]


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
        (item.symbol, item.interval, item.price_basis)
        for item in sorted(result.datasets, key=lambda item: item.symbol)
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
