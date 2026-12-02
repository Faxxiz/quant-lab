import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from backend.data.models import (
    Candle,
    CandleInterval,
    ImportRecord,
    Instrument,
    PriceBasis,
)
from backend.data.validation import normalize_candles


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
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """CREATE TABLE IF NOT EXISTS instruments (
                    symbol TEXT PRIMARY KEY,
                    name TEXT,
                    asset_type TEXT NOT NULL,
                    exchange TEXT,
                    currency TEXT,
                    provider_symbol TEXT NOT NULL
                )"""
            )
            connection.execute(
                """CREATE TABLE IF NOT EXISTS candles (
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
                    price_basis TEXT NOT NULL DEFAULT 'unadjusted',
                    CHECK (
                        (
                            interval = '1d'
                            AND session_date IS NOT NULL
                            AND timestamp_utc IS NULL
                        )
                        OR (
                            interval != '1d'
                            AND session_date IS NULL
                            AND timestamp_utc IS NOT NULL
                        )
                    )
                )"""
            )
            connection.execute(
                """CREATE TABLE IF NOT EXISTS import_runs (
                    import_id INTEGER PRIMARY KEY,
                    symbol TEXT NOT NULL REFERENCES instruments(symbol),
                    interval TEXT NOT NULL,
                    requested_start TEXT NOT NULL,
                    requested_end TEXT NOT NULL,
                    candles_received INTEGER NOT NULL,
                    candles_inserted INTEGER NOT NULL,
                    candles_updated INTEGER NOT NULL,
                    candles_unchanged INTEGER NOT NULL,
                    source TEXT NOT NULL,
                    price_basis TEXT NOT NULL,
                    imported_at TEXT NOT NULL
                )"""
            )
            columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(candles)")
            }
            if "price_basis" not in columns:
                connection.execute(
                    "ALTER TABLE candles ADD COLUMN price_basis TEXT "
                    "NOT NULL DEFAULT 'unadjusted'"
                )
            self._ensure_index(
                connection,
                table="candles",
                name="uq_daily_candle",
                columns=("symbol", "interval", "session_date", "price_basis"),
                unique=True,
                where="session_date IS NOT NULL",
            )
            self._ensure_index(
                connection,
                table="candles",
                name="uq_intraday_candle",
                columns=("symbol", "interval", "timestamp_utc", "price_basis"),
                unique=True,
                where="timestamp_utc IS NOT NULL",
            )
            self._ensure_index(
                connection,
                table="candles",
                name="ix_candle_history",
                columns=(
                    "symbol",
                    "interval",
                    "price_basis",
                    "session_date",
                    "timestamp_utc",
                ),
            )
            connection.execute(
                """CREATE INDEX IF NOT EXISTS ix_import_runs_symbol_time
                   ON import_runs(symbol, imported_at DESC)"""
            )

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
    def _save_instrument(
        connection: sqlite3.Connection, instrument: Instrument
    ) -> None:
        connection.execute(
            """INSERT INTO instruments
               (symbol, name, asset_type, exchange, currency, provider_symbol)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(symbol) DO UPDATE SET
                 name=excluded.name, asset_type=excluded.asset_type,
                 exchange=excluded.exchange, currency=excluded.currency,
                 provider_symbol=excluded.provider_symbol""",
            (
                instrument.symbol,
                instrument.name,
                instrument.asset_type.value,
                instrument.exchange,
                instrument.currency,
                instrument.provider_symbol,
            ),
        )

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
            self._save_instrument(connection, instrument)
            for item in normalized:
                key_column = "session_date" if item.session_date else "timestamp_utc"
                key_value = (
                    item.session_date.isoformat()
                    if item.session_date
                    else item.timestamp_utc.isoformat()
                )
                existing = connection.execute(
                    f"SELECT open, high, low, close, volume, source FROM candles "
                    f"WHERE symbol = ? AND interval = ? AND {key_column} = ? "
                    "AND price_basis = ?",
                    (
                        item.symbol,
                        item.interval.value,
                        key_value,
                        item.price_basis.value,
                    ),
                ).fetchone()
                if existing is None:
                    inserted += 1
                elif tuple(existing) == self._candle_values(item):
                    unchanged += 1
                else:
                    updated += 1
                connection.execute(
                    """INSERT INTO candles
                       (symbol, interval, session_date, timestamp_utc, open, high,
                        low, close, volume, source, price_basis)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT DO UPDATE SET
                         open=excluded.open, high=excluded.high, low=excluded.low,
                         close=excluded.close, volume=excluded.volume,
                         source=excluded.source""",
                    (
                        item.symbol,
                        item.interval.value,
                        item.session_date.isoformat() if item.session_date else None,
                        item.timestamp_utc.isoformat() if item.timestamp_utc else None,
                        item.open,
                        item.high,
                        item.low,
                        item.close,
                        item.volume,
                        item.source,
                        item.price_basis.value,
                    ),
                )
            cursor = connection.execute(
                """INSERT INTO import_runs
                   (symbol, interval, requested_start, requested_end,
                    candles_received, candles_inserted, candles_updated,
                    candles_unchanged, source, price_basis, imported_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    instrument.symbol,
                    CandleInterval.DAILY.value,
                    requested_start.isoformat(),
                    requested_end.isoformat(),
                    received,
                    inserted,
                    updated,
                    unchanged,
                    source,
                    price_basis.value,
                    timestamp.isoformat(),
                ),
            )
            import_id = cursor.lastrowid
        return ImportRecord(
            import_id=import_id,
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
        )

    def save_instrument(self, instrument: Instrument) -> None:
        with self._connect() as connection:
            self._save_instrument(connection, instrument)

    def save_candles(self, candles: list[Candle]) -> int:
        normalized = normalize_candles(candles)
        if not normalized:
            return 0
        with self._connect() as connection:
            for item in normalized:
                connection.execute(
                    """INSERT INTO candles
                       (symbol, interval, session_date, timestamp_utc, open, high,
                        low, close, volume, source, price_basis)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT DO UPDATE SET
                         open=excluded.open, high=excluded.high, low=excluded.low,
                         close=excluded.close, volume=excluded.volume,
                         source=excluded.source""",
                    (
                        item.symbol,
                        item.interval.value,
                        item.session_date.isoformat() if item.session_date else None,
                        item.timestamp_utc.isoformat() if item.timestamp_utc else None,
                        item.open,
                        item.high,
                        item.low,
                        item.close,
                        item.volume,
                        item.source,
                        item.price_basis.value,
                    ),
                )
        return len(normalized)

    def list_instruments(self) -> list[Instrument]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM instruments ORDER BY symbol"
            ).fetchall()
        return [Instrument.model_validate(dict(row)) for row in rows]

    def get_imports(
        self, symbol: str | None = None, limit: int = 100
    ) -> list[ImportRecord]:
        query = "SELECT * FROM import_runs"
        parameters: list[object] = []
        if symbol is not None:
            query += " WHERE symbol = ?"
            parameters.append(symbol)
        query += " ORDER BY import_id DESC LIMIT ?"
        parameters.append(limit)
        with self._connect() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [ImportRecord.model_validate(dict(row)) for row in rows]

    def get_candles(
        self,
        symbol: str,
        interval: CandleInterval,
        start: date | None = None,
        end: date | None = None,
        price_basis: PriceBasis = PriceBasis.ADJUSTED,
    ) -> list[Candle]:
        date_column = (
            "session_date" if interval == CandleInterval.DAILY else "timestamp_utc"
        )
        clauses = ["symbol = ?", "interval = ?", "price_basis = ?"]
        parameters: list[object] = [symbol, interval.value, price_basis.value]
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
            )
            for row in rows
        ]
