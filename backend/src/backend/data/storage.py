import hashlib
import json
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from math import isfinite
from pathlib import Path

from backend.data.models import (
    Candle,
    CandleInterval,
    DatasetCoverage,
    DatasetCoverageResponse,
    DatasetHealthCheck,
    DatasetIssue,
    ImportRecord,
    Instrument,
    PriceBasis,
)
from backend.data.validation import normalize_candles


class InstrumentIdentityError(ValueError):
    """An instrument request cannot be resolved to one consistent listing."""


def _finite_number(value: object) -> bool:
    return isinstance(value, (int, float)) and isfinite(value)


@dataclass(slots=True)
class _CoverageAccumulator:
    instrument_id: int
    symbol: str
    name: str | None
    asset_type: str
    exchange: str | None
    currency: str | None
    provider_symbol: str
    interval: str
    price_basis: str
    latest_imported_at: str | None
    import_source: str | None
    last_candle_source: str
    latest_candle_source: str | None = None
    latest_candle_key: str | None = None
    last_candle_id: int = -1
    first_date: str | None = None
    last_date: str | None = None
    candle_count: int = 0
    issues: defaultdict[str, int] = field(default_factory=lambda: defaultdict(int))


class SQLiteMarketDataStore:
    """Local SQLite persistence for instruments, candles, and import provenance."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _initialize(self) -> None:
        connection = self._connect()
        try:
            connection.execute("PRAGMA foreign_keys = OFF")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                tables = {
                    row["name"]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    )
                }
                if "instruments" in tables:
                    self._migrate_identity_v0(connection)
                else:
                    connection.execute("BEGIN IMMEDIATE")
                    self._create_schema(connection)
                    connection.execute("PRAGMA user_version = 3")
                    connection.commit()
                    version = 3
            current_version = connection.execute("PRAGMA user_version").fetchone()[0]
            if current_version == 1:
                connection.execute("BEGIN IMMEDIATE")
                SQLiteMarketDataStore._create_strategy_schema(connection)
                connection.execute("PRAGMA user_version = 2")
                connection.commit()
                current_version = 2
            if current_version == 2:
                connection.execute("BEGIN IMMEDIATE")
                SQLiteMarketDataStore._create_research_schema(connection)
                connection.execute("PRAGMA user_version = 3")
                connection.commit()
                current_version = 3
            if current_version == 3:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(
                    "ALTER TABLE research_runs ADD COLUMN results_json "
                    "TEXT NOT NULL DEFAULT '{}'"
                )
                connection.execute("PRAGMA user_version = 4")
                connection.commit()
                current_version = 4
            if current_version == 4:
                connection.execute("BEGIN IMMEDIATE")
                SQLiteMarketDataStore._migrate_research_snapshot_metadata(connection)
                connection.execute("PRAGMA user_version = 5")
                connection.commit()
                current_version = 5
            if current_version == 5:
                connection.execute("BEGIN IMMEDIATE")
                SQLiteMarketDataStore._create_agent_runtime_schema(connection)
                connection.execute("PRAGMA user_version = 6")
                connection.commit()
                current_version = 6
            if current_version != 6:
                raise RuntimeError(f"Unsupported market data schema version: {version}")
            connection.execute("PRAGMA foreign_keys = ON")
            violations = connection.execute("PRAGMA foreign_key_check").fetchall()
            if violations:
                raise RuntimeError("Market data database has foreign key violations")
        except Exception:
            if connection.in_transaction:
                connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _create_schema(connection: sqlite3.Connection) -> None:
        connection.execute(
            """CREATE TABLE instruments (
                instrument_id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                name TEXT,
                asset_type TEXT NOT NULL,
                exchange TEXT,
                currency TEXT,
                provider_symbol TEXT NOT NULL
            )"""
        )
        connection.execute("CREATE INDEX ix_instruments_symbol ON instruments(symbol)")
        connection.execute(
            """CREATE TABLE provider_instrument_keys (
                mapping_id INTEGER PRIMARY KEY,
                instrument_id INTEGER NOT NULL REFERENCES instruments(instrument_id),
                provider_name TEXT NOT NULL,
                provider_symbol TEXT NOT NULL,
                exchange_identifier TEXT,
                exchange_key TEXT NOT NULL,
                CHECK (exchange_key = COALESCE(exchange_identifier, '')),
                UNIQUE(provider_name, provider_symbol, exchange_key)
            )"""
        )
        connection.execute(
            """CREATE TABLE import_runs (
                import_id INTEGER PRIMARY KEY,
                instrument_id INTEGER NOT NULL REFERENCES instruments(instrument_id),
                symbol TEXT NOT NULL,
                interval TEXT NOT NULL,
                requested_start TEXT NOT NULL,
                requested_end TEXT NOT NULL,
                candles_received INTEGER NOT NULL,
                candles_inserted INTEGER NOT NULL,
                candles_updated INTEGER NOT NULL,
                candles_unchanged INTEGER NOT NULL,
                source TEXT NOT NULL,
                price_basis TEXT NOT NULL,
                imported_at TEXT NOT NULL,
                provider_symbol TEXT,
                provider_parameters_json TEXT
            )"""
        )
        connection.execute(
            """CREATE TABLE candles (
                id INTEGER PRIMARY KEY,
                instrument_id INTEGER NOT NULL REFERENCES instruments(instrument_id),
                symbol TEXT NOT NULL,
                interval TEXT NOT NULL,
                session_date TEXT,
                timestamp_utc TEXT,
                open REAL NOT NULL,
                high REAL NOT NULL,
                low REAL NOT NULL,
                close REAL NOT NULL,
                volume REAL,
                source TEXT NOT NULL,
                price_basis TEXT NOT NULL DEFAULT 'unadjusted',
                created_import_id INTEGER REFERENCES import_runs(import_id),
                last_updated_import_id INTEGER REFERENCES import_runs(import_id),
                CHECK (
                    (interval = '1d' AND session_date IS NOT NULL
                     AND timestamp_utc IS NULL)
                    OR (interval != '1d' AND session_date IS NULL
                        AND timestamp_utc IS NOT NULL)
                )
            )"""
        )
        SQLiteMarketDataStore._create_indexes(connection)
        SQLiteMarketDataStore._create_strategy_schema(connection)
        SQLiteMarketDataStore._create_research_schema(connection)

    @staticmethod
    def _create_strategy_schema(connection: sqlite3.Connection) -> None:
        connection.execute(
            """CREATE TABLE strategies (
                strategy_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT,
                status TEXT NOT NULL CHECK(status IN ('active', 'archived')),
                current_revision INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )"""
        )
        connection.execute(
            """CREATE TABLE strategy_revisions (
                strategy_id INTEGER NOT NULL REFERENCES strategies(strategy_id),
                revision INTEGER NOT NULL CHECK(revision > 0),
                definition_schema_version INTEGER NOT NULL,
                definition_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY(strategy_id, revision)
            )"""
        )

    @staticmethod
    def _create_research_schema(connection: sqlite3.Connection) -> None:
        connection.execute(
            """CREATE TABLE dataset_snapshots (
                snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
                schema_version INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                content_hash TEXT NOT NULL,
                instrument_ids_json TEXT NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                interval TEXT NOT NULL,
                price_basis TEXT NOT NULL,
                candle_count INTEGER NOT NULL CHECK(candle_count >= 0),
                warning_count INTEGER NOT NULL CHECK(warning_count >= 0),
                manifest_json TEXT NOT NULL
            )"""
        )
        connection.execute(
            """CREATE TABLE research_runs (
                run_id INTEGER PRIMARY KEY AUTOINCREMENT,
                snapshot_id INTEGER NOT NULL REFERENCES dataset_snapshots(snapshot_id),
                strategy_id INTEGER,
                strategy_revision INTEGER,
                configuration_json TEXT NOT NULL,
                engine_version TEXT,
                status TEXT NOT NULL CHECK(status IN ('created', 'queued', 'running',
                    'completed', 'failed', 'cancelled')),
                created_at TEXT NOT NULL,
                started_at TEXT,
                completed_at TEXT,
                warnings_json TEXT NOT NULL,
                validation_results_json TEXT NOT NULL,
                CHECK ((strategy_id IS NULL) = (strategy_revision IS NULL)),
                FOREIGN KEY(strategy_id, strategy_revision)
                    REFERENCES strategy_revisions(strategy_id, revision)
            )"""
        )
        connection.execute(
            "CREATE INDEX ix_research_runs_created ON research_runs(created_at DESC)"
        )

    @staticmethod
    def _create_agent_runtime_schema(connection: sqlite3.Connection) -> None:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS autonomous_agent_state (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                state_json TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS autonomous_agent_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                state TEXT NOT NULL, operation TEXT NOT NULL,
                detail TEXT NOT NULL, created_at TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS autonomous_agent_worker (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                owner TEXT NOT NULL, pid INTEGER NOT NULL, host TEXT NOT NULL,
                started_at TEXT NOT NULL
            )
        """)

    @staticmethod
    def _migrate_research_snapshot_metadata(
        connection: sqlite3.Connection,
    ) -> None:
        """Repair summary columns absent from some databases marked schema v4.

        Snapshot manifests are the canonical source for these fields. Additive
        columns and backfills run in the caller's transaction; malformed or
        tampered manifests abort the migration without changing stored rows.
        """
        table = connection.execute(
            "SELECT 1 FROM sqlite_master "
            "WHERE type='table' AND name='dataset_snapshots'"
        ).fetchone()
        if table is None:
            raise RuntimeError(
                "Schema v4 database is missing the dataset_snapshots table"
            )
        runs_table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_runs'"
        ).fetchone()
        if runs_table is None:
            raise RuntimeError("Schema v4 database is missing the research_runs table")
        run_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(research_runs)")
        }
        if "results_json" not in run_columns:
            connection.execute(
                "ALTER TABLE research_runs ADD COLUMN results_json "
                "TEXT NOT NULL DEFAULT '{}'"
            )
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(dataset_snapshots)")
        }
        required = {
            "instrument_ids_json": "TEXT NOT NULL DEFAULT '[]'",
            "start_date": "TEXT NOT NULL DEFAULT ''",
            "end_date": "TEXT NOT NULL DEFAULT ''",
            "interval": "TEXT NOT NULL DEFAULT ''",
            "price_basis": "TEXT NOT NULL DEFAULT ''",
        }
        missing_columns = set(required) - columns
        if not missing_columns:
            return
        for name, declaration in required.items():
            if name in missing_columns:
                connection.execute(
                    f"ALTER TABLE dataset_snapshots ADD COLUMN {name} {declaration}"
                )

        rows = connection.execute(
            "SELECT snapshot_id, content_hash, manifest_json FROM dataset_snapshots"
        ).fetchall()
        for row in rows:
            manifest_json = row["manifest_json"]
            if (
                hashlib.sha256(manifest_json.encode("utf-8")).hexdigest()
                != row["content_hash"]
            ):
                raise RuntimeError(
                    "Cannot migrate dataset snapshot "
                    f"{row['snapshot_id']}: manifest hash verification failed"
                )
            try:
                manifest = json.loads(manifest_json)
                instrument_ids = manifest["instrument_ids"]
                start_date = manifest["start"]
                end_date = manifest["end"]
                interval = manifest["interval"]
                price_basis = manifest["price_basis"]
                if (
                    not isinstance(instrument_ids, list)
                    or not instrument_ids
                    or not all(
                        isinstance(item, int)
                        and not isinstance(item, bool)
                        and item > 0
                        for item in instrument_ids
                    )
                    or not all(
                        isinstance(value, str) and value
                        for value in (start_date, end_date, interval, price_basis)
                    )
                ):
                    raise ValueError("invalid snapshot metadata")
            except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
                raise RuntimeError(
                    "Cannot migrate dataset snapshot "
                    f"{row['snapshot_id']}: manifest metadata is invalid"
                ) from error
            connection.execute(
                """UPDATE dataset_snapshots SET instrument_ids_json=?, start_date=?,
                   end_date=?, interval=?, price_basis=? WHERE snapshot_id=?""",
                (
                    json.dumps(instrument_ids, separators=(",", ":")),
                    start_date,
                    end_date,
                    interval,
                    price_basis,
                    row["snapshot_id"],
                ),
            )

    @staticmethod
    def _create_indexes(connection: sqlite3.Connection) -> None:
        connection.execute(
            """CREATE UNIQUE INDEX uq_daily_candle
               ON candles(instrument_id, interval, session_date, price_basis)
               WHERE session_date IS NOT NULL"""
        )
        connection.execute(
            """CREATE UNIQUE INDEX uq_intraday_candle
               ON candles(instrument_id, interval, timestamp_utc, price_basis)
               WHERE timestamp_utc IS NOT NULL"""
        )
        connection.execute(
            """CREATE INDEX ix_candle_history
               ON candles(instrument_id, interval, price_basis,
                          session_date, timestamp_utc)"""
        )
        connection.execute(
            """CREATE INDEX ix_import_runs_symbol_time
               ON import_runs(symbol, imported_at DESC)"""
        )
        connection.execute(
            """CREATE INDEX ix_import_runs_dataset_time
               ON import_runs(instrument_id, interval, price_basis,
                              imported_at DESC, import_id DESC)"""
        )

    def _migrate_identity_v0(self, connection: sqlite3.Connection) -> None:
        """Rebuild the legacy symbol-keyed schema atomically as schema version 1."""
        connection.execute("BEGIN IMMEDIATE")
        instrument_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(instruments)")
        }
        if not {"symbol", "provider_symbol", "asset_type"} <= instrument_columns:
            raise RuntimeError("Legacy instruments table is missing required columns")
        legacy_instruments = connection.execute(
            "SELECT * FROM instruments ORDER BY symbol"
        ).fetchall()
        legacy_imports = (
            connection.execute(
                "SELECT * FROM import_runs ORDER BY import_id"
            ).fetchall()
            if connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='import_runs'"
            ).fetchone()
            else []
        )
        legacy_candles = (
            connection.execute("SELECT * FROM candles ORDER BY id").fetchall()
            if connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='candles'"
            ).fetchone()
            else []
        )
        candle_columns = (
            {row["name"] for row in connection.execute("PRAGMA table_info(candles)")}
            if legacy_candles
            or connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='candles'"
            ).fetchone()
            else set()
        )
        connection.execute("DROP TABLE IF EXISTS instruments_new")
        connection.execute("DROP TABLE IF EXISTS provider_keys_new")
        connection.execute("DROP TABLE IF EXISTS import_runs_new")
        connection.execute("DROP TABLE IF EXISTS candles_new")
        connection.execute(
            """CREATE TABLE instruments_new (
                instrument_id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                name TEXT,
                asset_type TEXT NOT NULL,
                exchange TEXT,
                currency TEXT,
                provider_symbol TEXT NOT NULL
            )"""
        )
        connection.execute(
            """CREATE TABLE provider_keys_new (
                mapping_id INTEGER PRIMARY KEY,
                instrument_id INTEGER NOT NULL
                    REFERENCES instruments_new(instrument_id),
                provider_name TEXT NOT NULL,
                provider_symbol TEXT NOT NULL,
                exchange_identifier TEXT,
                exchange_key TEXT NOT NULL,
                CHECK (exchange_key = COALESCE(exchange_identifier, '')),
                UNIQUE(provider_name, provider_symbol, exchange_key)
            )"""
        )
        connection.execute(
            """CREATE TABLE import_runs_new (
                import_id INTEGER PRIMARY KEY,
                instrument_id INTEGER NOT NULL
                    REFERENCES instruments_new(instrument_id),
                symbol TEXT NOT NULL,
                interval TEXT NOT NULL,
                requested_start TEXT NOT NULL,
                requested_end TEXT NOT NULL,
                candles_received INTEGER NOT NULL,
                candles_inserted INTEGER NOT NULL,
                candles_updated INTEGER NOT NULL,
                candles_unchanged INTEGER NOT NULL,
                source TEXT NOT NULL,
                price_basis TEXT NOT NULL,
                imported_at TEXT NOT NULL,
                provider_symbol TEXT,
                provider_parameters_json TEXT
            )"""
        )
        connection.execute(
            """CREATE TABLE candles_new (
                id INTEGER PRIMARY KEY,
                instrument_id INTEGER NOT NULL
                    REFERENCES instruments_new(instrument_id),
                symbol TEXT NOT NULL,
                interval TEXT NOT NULL,
                session_date TEXT,
                timestamp_utc TEXT,
                open REAL NOT NULL,
                high REAL NOT NULL,
                low REAL NOT NULL,
                close REAL NOT NULL,
                volume REAL,
                source TEXT NOT NULL,
                price_basis TEXT NOT NULL DEFAULT 'unadjusted',
                created_import_id INTEGER REFERENCES import_runs_new(import_id),
                last_updated_import_id INTEGER REFERENCES import_runs_new(import_id),
                CHECK (
                    (interval = '1d' AND session_date IS NOT NULL
                     AND timestamp_utc IS NULL)
                    OR (interval != '1d' AND session_date IS NULL
                        AND timestamp_utc IS NOT NULL)
                )
            )"""
        )

        ids: dict[str, int] = {}
        instrument_sources: dict[str, set[str]] = defaultdict(set)
        for row in legacy_candles:
            instrument_sources[row["symbol"]].add(row["source"])
        for row in legacy_imports:
            instrument_sources[row["symbol"]].add(row["source"])
        for index, row in enumerate(legacy_instruments, start=1):
            symbol = row["symbol"]
            ids[symbol] = index
            connection.execute(
                """INSERT INTO instruments_new
                   (instrument_id, symbol, name, asset_type, exchange,
                    currency, provider_symbol)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    index,
                    symbol,
                    row["name"],
                    row["asset_type"],
                    row["exchange"],
                    row["currency"],
                    row["provider_symbol"],
                ),
            )

        provider_keys: dict[tuple[str, str, str], list[str]] = defaultdict(list)
        for row in legacy_instruments:
            symbol = row["symbol"]
            sources = instrument_sources[symbol]
            if len(sources) == 1:
                provider = next(iter(sources))
                exchange = row["exchange"] or ""
                provider_keys[(provider, row["provider_symbol"], exchange)].append(
                    symbol
                )
        for (provider, provider_symbol, exchange_key), symbols in provider_keys.items():
            if len(symbols) != 1:
                raise InstrumentIdentityError(
                    "Legacy provider identity is ambiguous; resolve it before migration"
                )
            symbol = symbols[0]
            exchange_identifier = exchange_key or None
            connection.execute(
                """INSERT INTO provider_keys_new
                   (instrument_id, provider_name, provider_symbol,
                    exchange_identifier, exchange_key)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    ids[symbol],
                    provider,
                    provider_symbol,
                    exchange_identifier,
                    exchange_key,
                ),
            )

        for row in legacy_imports:
            symbol = row["symbol"]
            connection.execute(
                """INSERT INTO import_runs_new
                   (import_id, instrument_id, symbol, interval, requested_start,
                    requested_end, candles_received, candles_inserted,
                    candles_updated, candles_unchanged, source, price_basis,
                    imported_at,
                    provider_symbol, provider_parameters_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL)""",
                (
                    row["import_id"],
                    ids[symbol],
                    symbol,
                    row["interval"],
                    row["requested_start"],
                    row["requested_end"],
                    row["candles_received"],
                    row["candles_inserted"],
                    row["candles_updated"],
                    row["candles_unchanged"],
                    row["source"],
                    row["price_basis"],
                    row["imported_at"],
                ),
            )

        for row in legacy_candles:
            symbol = row["symbol"]
            connection.execute(
                """INSERT INTO candles_new
                   (id, instrument_id, symbol, interval, session_date, timestamp_utc,
                    open, high, low, close, volume, source, price_basis,
                    created_import_id, last_updated_import_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL)""",
                (
                    row["id"],
                    ids[symbol],
                    symbol,
                    row["interval"],
                    row["session_date"],
                    row["timestamp_utc"],
                    row["open"],
                    row["high"],
                    row["low"],
                    row["close"],
                    row["volume"],
                    row["source"],
                    row["price_basis"]
                    if "price_basis" in candle_columns
                    else "unadjusted",
                ),
            )

        for table in ("candles", "import_runs", "instruments"):
            if connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone():
                connection.execute(f"DROP TABLE {table}")
        for old, new in (
            ("instruments_new", "instruments"),
            ("provider_keys_new", "provider_instrument_keys"),
            ("import_runs_new", "import_runs"),
            ("candles_new", "candles"),
        ):
            connection.execute(f"ALTER TABLE {old} RENAME TO {new}")
        connection.execute("CREATE INDEX ix_instruments_symbol ON instruments(symbol)")
        connection.execute(
            """CREATE INDEX ix_import_runs_symbol_time
               ON import_runs(symbol, imported_at DESC)"""
        )
        connection.execute(
            """CREATE INDEX ix_import_runs_dataset_time
               ON import_runs(instrument_id, interval, price_basis,
                              imported_at DESC, import_id DESC)"""
        )
        connection.execute(
            """CREATE UNIQUE INDEX uq_daily_candle
               ON candles(instrument_id, interval, session_date, price_basis)
               WHERE session_date IS NOT NULL"""
        )
        connection.execute(
            """CREATE UNIQUE INDEX uq_intraday_candle
               ON candles(instrument_id, interval, timestamp_utc, price_basis)
               WHERE timestamp_utc IS NOT NULL"""
        )
        connection.execute(
            """CREATE INDEX ix_candle_history
               ON candles(instrument_id, interval, price_basis,
                          session_date, timestamp_utc)"""
        )
        if connection.execute("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError("Migration produced foreign key violations")
        if connection.execute("SELECT COUNT(*) FROM instruments").fetchone()[0] != len(
            legacy_instruments
        ):
            raise RuntimeError("Instrument count changed during migration")
        if connection.execute("SELECT COUNT(*) FROM candles").fetchone()[0] != len(
            legacy_candles
        ):
            raise RuntimeError("Candle count changed during migration")
        if connection.execute("SELECT COUNT(*) FROM import_runs").fetchone()[0] != len(
            legacy_imports
        ):
            raise RuntimeError("Import count changed during migration")
        connection.execute("PRAGMA user_version = 1")
        connection.commit()

    @staticmethod
    def _ensure_index(
        connection: sqlite3.Connection,
        *,
        table: str,
        name: str,
        columns: tuple[str, ...],
        unique: bool = False,
        where: str | None = None,
    ) -> None:
        indexes = {
            row["name"]: row
            for row in connection.execute(f"PRAGMA index_list({table})")
        }
        existing = indexes.get(name)
        existing_columns = (
            tuple(
                row["name"] for row in connection.execute(f"PRAGMA index_info({name})")
            )
            if existing
            else ()
        )
        existing_sql_row = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = ?",
            (name,),
        ).fetchone()
        existing_sql = existing_sql_row["sql"] if existing_sql_row else None
        has_expected_filter = where is None or (
            existing_sql is not None
            and f"WHERE {where.upper()}" in " ".join(existing_sql.upper().split())
        )
        if (
            existing
            and existing_columns == columns
            and bool(existing["unique"]) == unique
            and has_expected_filter
        ):
            return

        connection.execute(f"DROP INDEX IF EXISTS {name}")
        unique_sql = "UNIQUE " if unique else ""
        filter_sql = f" WHERE {where}" if where else ""
        column_sql = ", ".join(columns)
        connection.execute(
            f"CREATE {unique_sql}INDEX {name} ON {table} ({column_sql}){filter_sql}"
        )

    @staticmethod
    def _insert_instrument(
        connection: sqlite3.Connection, instrument: Instrument
    ) -> int:
        fields = (
            instrument.symbol,
            instrument.name,
            instrument.asset_type.value,
            instrument.exchange,
            instrument.currency,
            instrument.provider_symbol,
        )
        if instrument.instrument_id is None:
            cursor = connection.execute(
                """INSERT INTO instruments
                   (symbol, name, asset_type, exchange, currency, provider_symbol)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                fields,
            )
            return int(cursor.lastrowid)
        connection.execute(
            """INSERT INTO instruments
               (instrument_id, symbol, name, asset_type, exchange,
                currency, provider_symbol)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (instrument.instrument_id, *fields),
        )
        return instrument.instrument_id

    @staticmethod
    def _insert_provider_key(
        connection: sqlite3.Connection,
        instrument_id: int,
        *,
        provider_name: str,
        provider_symbol: str,
        exchange_identifier: str | None,
    ) -> None:
        exchange_key = exchange_identifier or ""
        existing = connection.execute(
            """SELECT instrument_id FROM provider_instrument_keys
               WHERE provider_name = ? AND provider_symbol = ? AND exchange_key = ?""",
            (provider_name, provider_symbol, exchange_key),
        ).fetchone()
        if existing and existing["instrument_id"] != instrument_id:
            raise InstrumentIdentityError("Provider identifier is already assigned")
        if not existing and exchange_identifier is None:
            same_provider = connection.execute(
                """SELECT instrument_id FROM provider_instrument_keys
                   WHERE provider_name=? AND provider_symbol=?""",
                (provider_name, provider_symbol),
            ).fetchall()
            if (
                len(same_provider) == 1
                and same_provider[0]["instrument_id"] == instrument_id
            ):
                return
            if same_provider:
                raise InstrumentIdentityError(
                    "Provider identifier is ambiguous without an exchange identifier"
                )
        if not existing:
            connection.execute(
                """INSERT INTO provider_instrument_keys
                   (instrument_id, provider_name, provider_symbol,
                    exchange_identifier, exchange_key)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    instrument_id,
                    provider_name,
                    provider_symbol,
                    exchange_identifier,
                    exchange_key,
                ),
            )

    @staticmethod
    def _resolve_import_instrument(
        connection: sqlite3.Connection,
        instrument: Instrument,
        provider_name: str,
    ) -> int:
        if instrument.instrument_id is not None:
            row = connection.execute(
                "SELECT * FROM instruments WHERE instrument_id = ?",
                (instrument.instrument_id,),
            ).fetchone()
            if row is None:
                raise InstrumentIdentityError("Instrument ID is not stored locally")
            if row["symbol"] != instrument.symbol:
                raise InstrumentIdentityError("Instrument ID and symbol conflict")
            if row["asset_type"] != instrument.asset_type.value:
                raise InstrumentIdentityError("Instrument ID and asset type conflict")
            for field_name in ("exchange", "currency"):
                requested_value = getattr(instrument, field_name)
                if (
                    row[field_name]
                    and requested_value
                    and row[field_name] != requested_value
                ):
                    raise InstrumentIdentityError(
                        f"Instrument ID and {field_name} conflict"
                    )
            connection.execute(
                """UPDATE instruments SET exchange=COALESCE(exchange, ?),
                   currency=COALESCE(currency, ?), name=COALESCE(name, ?)
                   WHERE instrument_id=?""",
                (
                    instrument.exchange,
                    instrument.currency,
                    instrument.name,
                    instrument.instrument_id,
                ),
            )
            instrument_id = instrument.instrument_id
        else:
            matching_keys = connection.execute(
                """SELECT k.instrument_id, k.exchange_identifier, i.symbol
                   FROM provider_instrument_keys k
                   JOIN instruments i USING (instrument_id)
                   WHERE k.provider_name = ? AND k.provider_symbol = ?
                   ORDER BY k.instrument_id""",
                (provider_name, instrument.provider_symbol),
            ).fetchall()
            if instrument.exchange:
                matching_keys = [
                    row
                    for row in matching_keys
                    if row["exchange_identifier"] == instrument.exchange
                ]
            if len(matching_keys) > 1:
                raise InstrumentIdentityError(
                    "Provider identifier matches multiple stored listings"
                )
            if matching_keys:
                match = matching_keys[0]
                if match["symbol"] != instrument.symbol:
                    raise InstrumentIdentityError(
                        "Provider identifier is already mapped to a different symbol"
                    )
                instrument_id = match["instrument_id"]
            else:
                same_symbol = connection.execute(
                    "SELECT * FROM instruments WHERE symbol = ? ORDER BY instrument_id",
                    (instrument.symbol,),
                ).fetchall()
                if same_symbol:
                    exact = [
                        row
                        for row in same_symbol
                        if row["provider_symbol"] == instrument.provider_symbol
                        and row["exchange"] in (None, instrument.exchange)
                    ]
                    if len(exact) > 1:
                        raise InstrumentIdentityError(
                            "Provider symbol matches multiple listings; "
                            "supply instrument_id"
                        )
                    if exact:
                        row = exact[0]
                        instrument_id = row["instrument_id"]
                    elif len(same_symbol) == 1 or any(
                        key.provider_name == provider_name
                        and key.provider_symbol == instrument.provider_symbol
                        for key in instrument.provider_identifiers
                    ):
                        instrument_id = SQLiteMarketDataStore._insert_instrument(
                            connection, instrument
                        )
                        row = connection.execute(
                            "SELECT * FROM instruments WHERE instrument_id=?",
                            (instrument_id,),
                        ).fetchone()
                    else:
                        raise InstrumentIdentityError(
                            "Symbol is ambiguous; supply an instrument ID "
                            "or distinct provider key"
                        )
                    if row["asset_type"] != instrument.asset_type.value:
                        raise InstrumentIdentityError(
                            "Symbol already exists with a different asset type"
                        )
                    if (
                        row["currency"]
                        and instrument.currency
                        and row["currency"] != instrument.currency
                    ):
                        raise InstrumentIdentityError(
                            "Symbol already exists with a different currency"
                        )
                else:
                    instrument_id = SQLiteMarketDataStore._insert_instrument(
                        connection, instrument
                    )
        selected = connection.execute(
            "SELECT * FROM instruments WHERE instrument_id=?", (instrument_id,)
        ).fetchone()
        if selected["symbol"] != instrument.symbol:
            raise InstrumentIdentityError("Instrument ID and symbol conflict")
        if selected["asset_type"] != instrument.asset_type.value:
            raise InstrumentIdentityError("Instrument and asset type conflict")
        for field_name in ("exchange", "currency"):
            requested_value = getattr(instrument, field_name)
            if (
                selected[field_name]
                and requested_value
                and selected[field_name] != requested_value
            ):
                raise InstrumentIdentityError(f"Instrument and {field_name} conflict")
        connection.execute(
            """UPDATE instruments SET exchange=COALESCE(exchange, ?),
               currency=COALESCE(currency, ?), name=COALESCE(name, ?)
               WHERE instrument_id=?""",
            (
                instrument.exchange,
                instrument.currency,
                instrument.name,
                instrument_id,
            ),
        )
        SQLiteMarketDataStore._insert_provider_key(
            connection,
            instrument_id,
            provider_name=provider_name,
            provider_symbol=instrument.provider_symbol,
            exchange_identifier=instrument.exchange,
        )
        return instrument_id

    @staticmethod
    def _candle_values(item: Candle) -> tuple[object, ...]:
        return (
            item.open,
            item.high,
            item.low,
            item.close,
            item.volume,
            item.source,
        )

    def save_import(
        self,
        instrument: Instrument,
        candles: list[Candle],
        *,
        requested_start: date,
        requested_end: date,
        source: str,
        price_basis: PriceBasis,
        imported_at: datetime | None = None,
        provider_parameters: dict[str, object] | None = None,
    ) -> ImportRecord:
        normalized = normalize_candles(candles)
        if any(item.price_basis != price_basis for item in normalized):
            raise ValueError(
                "Every imported candle must match the declared price basis"
            )
        received = len(normalized)
        inserted = updated = unchanged = 0
        timestamp = (imported_at or datetime.now(UTC)).astimezone(UTC)
        with self._connect() as connection:
            instrument_id = self._resolve_import_instrument(
                connection, instrument, source
            )
            cursor = connection.execute(
                """INSERT INTO import_runs
                   (instrument_id, symbol, interval, requested_start, requested_end,
                    candles_received, candles_inserted, candles_updated,
                    candles_unchanged, source, price_basis, imported_at,
                    provider_symbol, provider_parameters_json)
                   VALUES (?, ?, ?, ?, ?, ?, 0, 0, 0, ?, ?, ?, ?, ?)""",
                (
                    instrument_id,
                    instrument.symbol,
                    CandleInterval.DAILY.value,
                    requested_start.isoformat(),
                    requested_end.isoformat(),
                    received,
                    source,
                    price_basis.value,
                    timestamp.isoformat(),
                    instrument.provider_symbol,
                    json.dumps(
                        provider_parameters, sort_keys=True, separators=(",", ":")
                    )
                    if provider_parameters is not None
                    else None,
                ),
            )
            import_id = int(cursor.lastrowid)
            for item in normalized:
                if item.symbol != instrument.symbol or (
                    item.instrument_id is not None
                    and item.instrument_id != instrument_id
                ):
                    raise ValueError("Every imported candle must match the instrument")
                key_column = "session_date" if item.session_date else "timestamp_utc"
                key_value = (
                    item.session_date.isoformat()
                    if item.session_date
                    else item.timestamp_utc.isoformat()
                )
                existing = connection.execute(
                    "SELECT open, high, low, close, volume, source, "
                    "created_import_id, "
                    f"last_updated_import_id FROM candles "
                    f"WHERE instrument_id = ? AND interval = ? AND {key_column} = ? "
                    "AND price_basis = ?",
                    (
                        instrument_id,
                        item.interval.value,
                        key_value,
                        item.price_basis.value,
                    ),
                ).fetchone()
                if existing is None:
                    inserted += 1
                    connection.execute(
                        """INSERT INTO candles
                           (instrument_id, symbol, interval, session_date,
                            timestamp_utc,
                            open, high, low, close, volume, source, price_basis,
                            created_import_id, last_updated_import_id)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            instrument_id,
                            instrument.symbol,
                            item.interval.value,
                            item.session_date.isoformat()
                            if item.session_date
                            else None,
                            item.timestamp_utc.isoformat()
                            if item.timestamp_utc
                            else None,
                            item.open,
                            item.high,
                            item.low,
                            item.close,
                            item.volume,
                            item.source,
                            item.price_basis.value,
                            import_id,
                            import_id,
                        ),
                    )
                elif tuple(existing[:6]) == self._candle_values(item):
                    unchanged += 1
                else:
                    updated += 1
                    # A source-only difference is a changed stored candle: it
                    # increments updated and advances the updater reference.
                    connection.execute(
                        f"""UPDATE candles SET open=?, high=?, low=?, close=?, volume=?,
                                   source=?, symbol=?, last_updated_import_id=?
                            WHERE instrument_id=? AND interval=? AND {key_column}=?
                              AND price_basis=?""",
                        (
                            item.open,
                            item.high,
                            item.low,
                            item.close,
                            item.volume,
                            item.source,
                            instrument.symbol,
                            import_id,
                            instrument_id,
                            item.interval.value,
                            key_value,
                            item.price_basis.value,
                        ),
                    )
            connection.execute(
                """UPDATE import_runs SET candles_inserted=?, candles_updated=?,
                   candles_unchanged=? WHERE import_id=?""",
                (inserted, updated, unchanged, import_id),
            )
        return ImportRecord(
            import_id=import_id,
            instrument_id=instrument_id,
            symbol=instrument.symbol,
            interval=CandleInterval.DAILY,
            requested_start=requested_start,
            requested_end=requested_end,
            candles_received=received,
            candles_inserted=inserted,
            candles_updated=updated,
            candles_unchanged=unchanged,
            source=source,
            price_basis=price_basis,
            imported_at=timestamp,
            provider_symbol=instrument.provider_symbol,
            provider_parameters=provider_parameters,
        )

    def save_instrument(self, instrument: Instrument) -> int:
        with self._connect() as connection:
            instrument_id = self._insert_instrument(connection, instrument)
            for identifier in instrument.provider_identifiers:
                self._insert_provider_key(
                    connection,
                    instrument_id,
                    provider_name=identifier.provider_name,
                    provider_symbol=identifier.provider_symbol,
                    exchange_identifier=identifier.exchange_identifier,
                )
        return instrument_id

    def save_candles(self, candles: list[Candle]) -> int:
        normalized = normalize_candles(candles)
        if not normalized:
            return 0
        with self._connect() as connection:
            for item in normalized:
                instrument_id = item.instrument_id
                if instrument_id is None:
                    matches = connection.execute(
                        "SELECT instrument_id FROM instruments WHERE symbol=?",
                        (item.symbol,),
                    ).fetchall()
                    if len(matches) != 1:
                        raise InstrumentIdentityError(
                            "Candle symbol is missing or ambiguous; "
                            "instrument ID required"
                        )
                    instrument_id = matches[0]["instrument_id"]
                key_column = "session_date" if item.session_date else "timestamp_utc"
                key_value = (
                    item.session_date.isoformat()
                    if item.session_date
                    else item.timestamp_utc.isoformat()
                )
                existing = connection.execute(
                    f"""SELECT open, high, low, close, volume, source
                        FROM candles WHERE instrument_id=? AND interval=?
                         AND {key_column}=? AND price_basis=?""",
                    (
                        instrument_id,
                        item.interval.value,
                        key_value,
                        item.price_basis.value,
                    ),
                ).fetchone()
                if existing is None:
                    connection.execute(
                        """INSERT INTO candles
                           (instrument_id, symbol, interval, session_date,
                            timestamp_utc,
                            open, high, low, close, volume, source, price_basis)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            instrument_id,
                            item.symbol,
                            item.interval.value,
                            item.session_date.isoformat()
                            if item.session_date
                            else None,
                            item.timestamp_utc.isoformat()
                            if item.timestamp_utc
                            else None,
                            item.open,
                            item.high,
                            item.low,
                            item.close,
                            item.volume,
                            item.source,
                            item.price_basis.value,
                        ),
                    )
                elif tuple(existing) != self._candle_values(item):
                    connection.execute(
                        f"""UPDATE candles SET open=?, high=?, low=?, close=?, volume=?,
                           source=?, last_updated_import_id=NULL
                           WHERE instrument_id=? AND interval=? AND {key_column}=?
                             AND price_basis=?""",
                        (
                            item.open,
                            item.high,
                            item.low,
                            item.close,
                            item.volume,
                            item.source,
                            instrument_id,
                            item.interval.value,
                            key_value,
                            item.price_basis.value,
                        ),
                    )
        return len(normalized)

    def list_instruments(self) -> list[Instrument]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM instruments ORDER BY symbol, exchange, instrument_id"
            ).fetchall()
            identifiers = connection.execute(
                """SELECT instrument_id, provider_name, provider_symbol,
                          exchange_identifier
                   FROM provider_instrument_keys
                   ORDER BY provider_name, provider_symbol, exchange_key"""
            ).fetchall()
        by_instrument: defaultdict[int, list[dict[str, object]]] = defaultdict(list)
        for row in identifiers:
            by_instrument[row["instrument_id"]].append(
                {
                    "provider_name": row["provider_name"],
                    "provider_symbol": row["provider_symbol"],
                    "exchange_identifier": row["exchange_identifier"],
                }
            )
        result = []
        for row in rows:
            fields = dict(row)
            fields["provider_identifiers"] = by_instrument[row["instrument_id"]]
            result.append(Instrument.model_validate(fields))
        return result

    def get_instrument(self, instrument_id: int) -> Instrument | None:
        return next(
            (
                item
                for item in self.list_instruments()
                if item.instrument_id == instrument_id
            ),
            None,
        )

    def find_instruments_by_symbol(self, symbol: str) -> list[Instrument]:
        return [item for item in self.list_instruments() if item.symbol == symbol]

    def get_coverage(self) -> DatasetCoverageResponse:
        """Summarize locally stored candles and deterministic quality checks."""
        groups: dict[tuple[int, str, str], _CoverageAccumulator] = {}
        with self._connect() as connection:
            # Keep instruments and candle summaries on one SQLite read snapshot.
            connection.execute("BEGIN")
            instrument_rows = connection.execute(
                "SELECT * FROM instruments ORDER BY symbol, exchange, instrument_id"
            ).fetchall()
            identifier_rows = connection.execute(
                """SELECT instrument_id, provider_name, provider_symbol,
                          exchange_identifier
                   FROM provider_instrument_keys"""
            ).fetchall()
            identifiers_by_id: defaultdict[int, list[dict[str, object]]] = defaultdict(
                list
            )
            for identifier in identifier_rows:
                identifiers_by_id[identifier["instrument_id"]].append(
                    {
                        "provider_name": identifier["provider_name"],
                        "provider_symbol": identifier["provider_symbol"],
                        "exchange_identifier": identifier["exchange_identifier"],
                    }
                )
            instruments = []
            for row in instrument_rows:
                fields = dict(row)
                fields["provider_identifiers"] = identifiers_by_id[row["instrument_id"]]
                instruments.append(Instrument.model_validate(fields))
            rows = connection.execute(
                """WITH dataset_keys AS (
                       SELECT DISTINCT instrument_id, interval, price_basis FROM candles
                   ), latest_import AS (
                       SELECT r.instrument_id, r.interval, r.price_basis,
                              r.source, r.imported_at,
                              ROW_NUMBER() OVER (
                                  PARTITION BY r.instrument_id, r.interval,
                                              r.price_basis
                                  ORDER BY r.imported_at DESC, r.import_id DESC
                              ) AS rank
                       FROM import_runs r
                       JOIN dataset_keys k
                         ON k.instrument_id = r.instrument_id
                        AND k.interval = r.interval
                        AND k.price_basis = r.price_basis
                   )
                   SELECT c.*, i.name, i.asset_type, i.exchange, i.currency,
                          i.provider_symbol,
                          li.source AS import_source,
                          li.imported_at AS latest_imported_at
                   FROM candles c
                   JOIN instruments i ON i.instrument_id = c.instrument_id
                   LEFT JOIN latest_import li
                     ON li.instrument_id = c.instrument_id AND li.interval = c.interval
                    AND li.price_basis = c.price_basis AND li.rank = 1
                   """
            )
            for candle in rows:
                symbol = candle["symbol"]
                interval = candle["interval"]
                basis = candle["price_basis"]
                instrument_id = candle["instrument_id"]
                group_key = (instrument_id, interval, basis)
                group = groups.get(group_key)
                if group is None:
                    group = _CoverageAccumulator(
                        instrument_id=instrument_id,
                        symbol=symbol,
                        name=candle["name"],
                        asset_type=candle["asset_type"],
                        exchange=candle["exchange"],
                        currency=candle["currency"],
                        provider_symbol=candle["provider_symbol"],
                        interval=interval,
                        price_basis=basis,
                        latest_imported_at=candle["latest_imported_at"],
                        import_source=candle["import_source"],
                        last_candle_source=candle["source"],
                    )
                    groups[group_key] = group
                group.candle_count += 1
                if candle["id"] > group.last_candle_id:
                    group.last_candle_id = candle["id"]
                    group.last_candle_source = candle["source"]
                issues = group.issues
                key_column = "session_date" if interval == "1d" else "timestamp_utc"
                key = candle[key_column]
                if key is None:
                    issues["missing_timestamp"] += 1
                else:
                    try:
                        if interval == CandleInterval.DAILY.value:
                            normalized_key = date.fromisoformat(key).isoformat()
                        else:
                            parsed = datetime.fromisoformat(key)
                            if parsed.tzinfo is None:
                                raise ValueError("Intraday timestamp has no timezone")
                            normalized_key = parsed.astimezone(UTC).isoformat()
                    except (TypeError, ValueError):
                        issues["invalid_timestamp"] += 1
                    else:
                        if (
                            group.first_date is None
                            or normalized_key < group.first_date
                        ):
                            group.first_date = normalized_key
                        if group.last_date is None or normalized_key > group.last_date:
                            group.last_date = normalized_key
                        if (
                            group.latest_candle_key is None
                            or normalized_key >= group.latest_candle_key
                        ):
                            group.latest_candle_key = normalized_key
                            group.latest_candle_source = candle["source"]
                if (interval == "1d" and candle["timestamp_utc"] is not None) or (
                    interval != "1d" and candle["session_date"] is not None
                ):
                    issues["invalid_timestamp"] += 1

                values = [candle[column] for column in ("open", "high", "low", "close")]
                if any(value is None for value in values):
                    issues["missing_price"] += 1
                if any(
                    value is not None and not _finite_number(value) for value in values
                ):
                    issues["non_finite_price"] += 1
                finite_prices = all(_finite_number(value) for value in values)
                if finite_prices and any(value <= 0 for value in values):
                    issues["non_positive_price"] += 1
                if finite_prices:
                    checks = {
                        "high_below_open": values[1] < values[0],
                        "high_below_close": values[1] < values[3],
                        "high_below_low": values[1] < values[2],
                        "low_above_open": values[2] > values[0],
                        "low_above_close": values[2] > values[3],
                    }
                    for code, failed in checks.items():
                        if failed:
                            issues[code] += 1
                volume = candle["volume"]
                if volume is not None and not _finite_number(volume):
                    issues["non_finite_volume"] += 1
                elif volume is not None and volume < 0:
                    issues["negative_volume"] += 1

        datasets = []
        for group_key in sorted(
            groups,
            key=lambda key: (
                groups[key].symbol,
                key[1],
                key[2],
                groups[key].instrument_id,
            ),
        ):
            group = groups[group_key]
            datasets.append(
                DatasetCoverage(
                    instrument_id=group.instrument_id,
                    symbol=group.symbol,
                    name=group.name,
                    asset_type=group.asset_type,
                    exchange=group.exchange,
                    currency=group.currency,
                    provider_symbol=group.provider_symbol,
                    interval=group.interval,
                    price_basis=group.price_basis,
                    first_date=group.first_date or "",
                    last_date=group.last_date or "",
                    candle_count=group.candle_count,
                    latest_imported_at=group.latest_imported_at,
                    provider=(
                        group.import_source
                        or group.latest_candle_source
                        or group.last_candle_source
                    ),
                    issues=[
                        DatasetIssue(code=code, count=count)
                        for code, count in sorted(group.issues.items())
                        if count
                    ],
                )
            )

        instruments_with_data = {dataset.instrument_id for dataset in datasets}
        return DatasetCoverageResponse(
            instrument_count=len(instruments_with_data),
            candle_count=sum(dataset.candle_count for dataset in datasets),
            datasets=datasets,
            instruments_without_data=[
                item
                for item in instruments
                if item.instrument_id not in instruments_with_data
            ],
            checks=[
                DatasetHealthCheck(code="ohlc_relationships", status="checked"),
                DatasetHealthCheck(code="price_sign_and_finiteness", status="checked"),
                DatasetHealthCheck(code="volume_sign_and_finiteness", status="checked"),
                DatasetHealthCheck(code="timestamp_validity", status="checked"),
                DatasetHealthCheck(
                    code="duplicate_identity",
                    status="enforced_by_database_unique_indexes",
                ),
                DatasetHealthCheck(
                    code="missing_trading_sessions",
                    status="not_checked; exchange calendars are unavailable",
                ),
            ],
        )

    def get_imports(
        self,
        symbol: str | None = None,
        limit: int = 100,
        instrument_id: int | None = None,
    ) -> list[ImportRecord]:
        clauses: list[str] = []
        parameters: list[object] = []
        if instrument_id is not None:
            clauses.append("instrument_id = ?")
            parameters.append(instrument_id)
        elif symbol is not None:
            matches = self.find_instruments_by_symbol(symbol)
            if len(matches) > 1:
                raise InstrumentIdentityError(
                    "Symbol is ambiguous; supply instrument_id"
                )
            if not matches:
                return []
            clauses.append("instrument_id = ?")
            parameters.append(matches[0].instrument_id)
        if symbol is not None and instrument_id is not None:
            clauses.append("symbol = ?")
            parameters.append(symbol)
        query = "SELECT * FROM import_runs"
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY import_id DESC LIMIT ?"
        parameters.append(limit)
        with self._connect() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [
            ImportRecord(
                import_id=row["import_id"],
                instrument_id=row["instrument_id"],
                symbol=row["symbol"],
                interval=row["interval"],
                requested_start=row["requested_start"],
                requested_end=row["requested_end"],
                candles_received=row["candles_received"],
                candles_inserted=row["candles_inserted"],
                candles_updated=row["candles_updated"],
                candles_unchanged=row["candles_unchanged"],
                source=row["source"],
                price_basis=row["price_basis"],
                imported_at=row["imported_at"],
                provider_symbol=row["provider_symbol"],
                provider_parameters=(
                    json.loads(row["provider_parameters_json"])
                    if row["provider_parameters_json"] is not None
                    else None
                ),
            )
            for row in rows
        ]

    def get_candles(
        self,
        symbol: str | int,
        interval: CandleInterval,
        start: date | None = None,
        end: date | None = None,
        price_basis: PriceBasis = PriceBasis.ADJUSTED,
    ) -> list[Candle]:
        date_column = (
            "session_date" if interval == CandleInterval.DAILY else "timestamp_utc"
        )
        if isinstance(symbol, int):
            instrument_id = symbol
        else:
            matches = self.find_instruments_by_symbol(symbol)
            if len(matches) > 1:
                raise InstrumentIdentityError(
                    "Symbol is ambiguous; supply instrument_id"
                )
            if not matches:
                return []
            instrument_id = matches[0].instrument_id
        clauses = ["instrument_id = ?", "interval = ?", "price_basis = ?"]
        parameters: list[object] = [instrument_id, interval.value, price_basis.value]
        if start is not None:
            clauses.append(f"{date_column} >= ?")
            parameters.append(start.isoformat())
        if end is not None:
            if interval == CandleInterval.DAILY:
                clauses.append(f"{date_column} <= ?")
                parameters.append(end.isoformat())
            else:
                clauses.append(f"{date_column} < ?")
                parameters.append((end + timedelta(days=1)).isoformat())
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT * FROM candles WHERE {' AND '.join(clauses)} "
                f"ORDER BY {date_column}",
                parameters,
            ).fetchall()
        return [
            Candle(
                instrument_id=row["instrument_id"],
                symbol=row["symbol"],
                interval=row["interval"],
                price_basis=row["price_basis"],
                session_date=date.fromisoformat(row["session_date"])
                if row["session_date"]
                else None,
                timestamp_utc=datetime.fromisoformat(row["timestamp_utc"])
                if row["timestamp_utc"]
                else None,
                open=row["open"],
                high=row["high"],
                low=row["low"],
                close=row["close"],
                volume=row["volume"],
                source=row["source"],
                created_import_id=row["created_import_id"],
                last_updated_import_id=row["last_updated_import_id"],
            )
            for row in rows
        ]
