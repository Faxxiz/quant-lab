import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from backend.data.models import Candle, CandleInterval, Instrument
from backend.data.validation import normalize_candles


class SQLiteMarketDataStore:
    """Local SQLite persistence for instrument metadata and normalized candles."""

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
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS instruments (
                    symbol TEXT PRIMARY KEY,
                    name TEXT,
                    asset_type TEXT NOT NULL,
                    exchange TEXT,
                    currency TEXT,
                    provider_symbol TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS candles (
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
                );
                CREATE UNIQUE INDEX IF NOT EXISTS uq_daily_candle
                    ON candles(symbol, interval, session_date)
                    WHERE session_date IS NOT NULL;
                CREATE UNIQUE INDEX IF NOT EXISTS uq_intraday_candle
                    ON candles(symbol, interval, timestamp_utc)
                    WHERE timestamp_utc IS NOT NULL;
                CREATE INDEX IF NOT EXISTS ix_candle_history
                    ON candles(symbol, interval, session_date, timestamp_utc);
                """
            )

    def save_instrument(self, instrument: Instrument) -> None:
        with self._connect() as connection:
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

    def save_candles(self, candles: list[Candle]) -> int:
        normalized = normalize_candles(candles)
        if not normalized:
            return 0
        rows = [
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
            )
            for item in normalized
        ]
        with self._connect() as connection:
            connection.executemany(
                """INSERT INTO candles
                   (symbol, interval, session_date, timestamp_utc, open, high,
                    low, close, volume, source)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT DO UPDATE SET
                     open=excluded.open, high=excluded.high, low=excluded.low,
                     close=excluded.close, volume=excluded.volume,
                     source=excluded.source""",
                rows,
            )
        return len(normalized)

    def list_instruments(self) -> list[Instrument]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM instruments ORDER BY symbol"
            ).fetchall()
        return [Instrument.model_validate(dict(row)) for row in rows]

    def get_candles(
        self,
        symbol: str,
        interval: CandleInterval,
        start: date | None = None,
        end: date | None = None,
    ) -> list[Candle]:
        date_column = (
            "session_date" if interval == CandleInterval.DAILY else "timestamp_utc"
        )
        clauses = ["symbol = ?", "interval = ?"]
        parameters: list[str] = [symbol, interval.value]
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
