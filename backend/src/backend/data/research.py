from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, date, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.data.models import (
    Candle,
    CandleInterval,
    ImportRecord,
    Instrument,
    PriceBasis,
)


def canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


class DatasetSnapshotRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instrument_ids: list[int] = Field(min_length=1, max_length=100)
    start: date
    end: date
    interval: CandleInterval
    price_basis: PriceBasis

    @model_validator(mode="after")
    def validate_request(self) -> DatasetSnapshotRequest:
        if self.end < self.start:
            raise ValueError("end must be on or after start")
        if len(set(self.instrument_ids)) != len(self.instrument_ids):
            raise ValueError("instrument_ids must be unique")
        if any(isinstance(item, bool) or item < 1 for item in self.instrument_ids):
            raise ValueError("instrument_ids must be positive integers")
        self.instrument_ids.sort()
        return self


class SnapshotWarning(BaseModel):
    code: str
    message: str
    instrument_id: int | None = None
    count: int = Field(default=1, ge=1)


class DatasetManifest(BaseModel):
    manifest_schema_version: int = 1
    instrument_ids: list[int]
    start: date
    end: date
    interval: CandleInterval
    price_basis: PriceBasis
    instruments: list[Instrument]
    candles: list[Candle]
    imports: list[ImportRecord]
    warnings: list[SnapshotWarning]


class DatasetSnapshot(BaseModel):
    snapshot_id: int
    created_at: datetime
    content_hash: str
    candle_count: int
    warning_count: int
    manifest: DatasetManifest


class DatasetSnapshotSummary(BaseModel):
    snapshot_id: int
    created_at: datetime
    content_hash: str
    candle_count: int
    warning_count: int
    instrument_ids: list[int]
    start: date
    end: date
    interval: CandleInterval
    price_basis: PriceBasis


class ResearchRunStatus(StrEnum):
    CREATED = "created"
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ResearchRunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_id: int = Field(gt=0)
    strategy_id: int | None = Field(default=None, gt=0)
    strategy_revision: int | None = Field(default=None, gt=0)
    configuration: dict[str, Any] = Field(default_factory=dict)
    engine_version: str | None = Field(default=None, max_length=100)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_strategy_reference(self) -> ResearchRunCreate:
        if (self.strategy_id is None) != (self.strategy_revision is None):
            raise ValueError(
                "strategy_id and strategy_revision must be supplied together"
            )
        return self

    def validate_json(self) -> None:
        try:
            canonical_json(self.configuration)
        except (TypeError, ValueError) as error:
            raise ValueError("configuration must contain finite JSON values") from error


class ResearchRunRecord(BaseModel):
    run_id: int
    snapshot_id: int
    strategy_id: int | None
    strategy_revision: int | None
    configuration: dict[str, Any]
    engine_version: str | None
    status: ResearchRunStatus
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    warnings: list[str]
    validation_results: dict[str, Any]
    results: dict[str, Any]


class ResearchRunStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ResearchRunStatus
    warnings: list[str] | None = None
    validation_results: dict[str, Any] | None = None
    results: dict[str, Any] | None = None
    engine_version: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def validate_json(self) -> ResearchRunStatusUpdate:
        try:
            if self.validation_results is not None:
                canonical_json(self.validation_results)
            if self.results is not None:
                canonical_json(self.results)
        except (TypeError, ValueError) as error:
            raise ValueError(
                "run results and validation metadata must contain finite JSON values"
            ) from error
        return self


class SnapshotIntegrityError(RuntimeError):
    pass


class SnapshotInstrumentNotFound(Exception):
    def __init__(self, instrument_ids: list[int]) -> None:
        self.instrument_ids = instrument_ids


class ResearchResourceNotFound(Exception):
    pass


class InvalidRunTransition(ValueError):
    pass


class SQLiteResearchStore:
    """Immutable dataset snapshots and durable research-run records."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    @staticmethod
    def _snapshot_from_row(row: sqlite3.Row) -> DatasetSnapshot:
        manifest_json = row["manifest_json"]
        if (
            hashlib.sha256(manifest_json.encode("utf-8")).hexdigest()
            != row["content_hash"]
        ):
            raise SnapshotIntegrityError(
                f"Snapshot {row['snapshot_id']} content hash does not match stored data"
            )
        return DatasetSnapshot(
            snapshot_id=row["snapshot_id"],
            created_at=row["created_at"],
            content_hash=row["content_hash"],
            candle_count=row["candle_count"],
            warning_count=row["warning_count"],
            manifest=DatasetManifest.model_validate_json(manifest_json),
        )

    def create_snapshot(self, request: DatasetSnapshotRequest) -> DatasetSnapshot:
        with self._connect() as db:
            # Reserve the write transaction up front so every captured row belongs
            # to one stable database view through insertion of the snapshot.
            db.execute("BEGIN IMMEDIATE")
            placeholders = ",".join("?" for _ in request.instrument_ids)
            instrument_rows = db.execute(
                f"SELECT * FROM instruments WHERE instrument_id IN ({placeholders})",
                request.instrument_ids,
            ).fetchall()
            by_id = {row["instrument_id"]: row for row in instrument_rows}
            missing = sorted(set(request.instrument_ids) - set(by_id))
            if missing:
                raise SnapshotInstrumentNotFound(missing)
            provider_rows = db.execute(
                f"""SELECT instrument_id, provider_name, provider_symbol,
                           exchange_identifier FROM provider_instrument_keys
                    WHERE instrument_id IN ({placeholders})
                    ORDER BY instrument_id, provider_name, provider_symbol""",
                request.instrument_ids,
            ).fetchall()
            provider_by_id: dict[int, list[dict[str, object]]] = {
                instrument_id: [] for instrument_id in request.instrument_ids
            }
            for row in provider_rows:
                provider_by_id[row["instrument_id"]].append(
                    {
                        "provider_name": row["provider_name"],
                        "provider_symbol": row["provider_symbol"],
                        "exchange_identifier": row["exchange_identifier"],
                    }
                )
            instruments = [
                Instrument.model_validate(
                    {
                        **dict(by_id[instrument_id]),
                        "provider_identifiers": provider_by_id[instrument_id],
                    }
                )
                for instrument_id in request.instrument_ids
            ]
            date_column = (
                "session_date"
                if request.interval == CandleInterval.DAILY
                else "timestamp_utc"
            )
            date_expression = (
                date_column
                if request.interval == CandleInterval.DAILY
                else f"substr({date_column}, 1, 10)"
            )
            candle_rows = db.execute(
                f"""SELECT * FROM candles WHERE instrument_id IN ({placeholders})
                    AND interval=? AND price_basis=?
                    AND {date_expression} >= ? AND {date_expression} <= ?
                    ORDER BY instrument_id, {date_column}""",
                (
                    *request.instrument_ids,
                    request.interval.value,
                    request.price_basis.value,
                    request.start.isoformat(),
                    request.end.isoformat(),
                ),
            ).fetchall()
            candles = [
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
                for row in candle_rows
            ]
            lineage_ids = {
                import_id
                for row in candle_rows
                for import_id in (
                    row["created_import_id"],
                    row["last_updated_import_id"],
                )
                if import_id is not None
            }
            overlapping_imports = db.execute(
                f"""SELECT * FROM import_runs WHERE instrument_id IN ({placeholders})
                    AND interval=? AND price_basis=? AND requested_start <= ?
                    AND requested_end >= ?""",
                (
                    *request.instrument_ids,
                    request.interval.value,
                    request.price_basis.value,
                    request.end.isoformat(),
                    request.start.isoformat(),
                ),
            ).fetchall()
            imports_by_id = {row["import_id"]: row for row in overlapping_imports}
            if lineage_ids:
                lineage_placeholders = ",".join("?" for _ in lineage_ids)
                lineage_rows = db.execute(
                    "SELECT * FROM import_runs WHERE import_id IN "
                    f"({lineage_placeholders})",
                    sorted(lineage_ids),
                ).fetchall()
                imports_by_id.update({row["import_id"]: row for row in lineage_rows})
            imports = [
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
                    provider_parameters=json.loads(row["provider_parameters_json"])
                    if row["provider_parameters_json"]
                    else None,
                )
                for row in sorted(
                    imports_by_id.values(), key=lambda item: item["import_id"]
                )
            ]
            warnings: list[SnapshotWarning] = []
            candles_by_id: dict[int, list[Candle]] = {
                item: [] for item in request.instrument_ids
            }
            for candle in candles:
                candles_by_id[candle.instrument_id or 0].append(candle)
            for instrument in instruments:
                selected = candles_by_id[instrument.instrument_id or 0]
                if not selected:
                    warnings.append(
                        SnapshotWarning(
                            code="no_candles",
                            instrument_id=instrument.instrument_id,
                            message=(
                                f"No matching candles are stored for "
                                f"{instrument.symbol} in the requested selection."
                            ),
                        )
                    )
                    continue
                keys = [
                    candle.session_date or candle.timestamp_utc.date()
                    for candle in selected
                ]
                if min(keys) > request.start or max(keys) < request.end:
                    warnings.append(
                        SnapshotWarning(
                            code="observed_range_shorter_than_requested",
                            instrument_id=instrument.instrument_id,
                            message=(
                                "Stored candles do not reach both requested boundary "
                                "dates; without exchange calendars, non-trading days "
                                "cannot be distinguished from missing data."
                            ),
                        )
                    )
                missing_volume = sum(candle.volume is None for candle in selected)
                if missing_volume:
                    warnings.append(
                        SnapshotWarning(
                            code="missing_volume",
                            instrument_id=instrument.instrument_id,
                            count=missing_volume,
                            message=(
                                f"{missing_volume} selected candles have no "
                                "volume value."
                            ),
                        )
                    )
                if any(
                    candle.created_import_id is None
                    and candle.last_updated_import_id is None
                    for candle in selected
                ):
                    warnings.append(
                        SnapshotWarning(
                            code="incomplete_import_lineage",
                            instrument_id=instrument.instrument_id,
                            message=(
                                "Some selected candles have no import "
                                "provenance reference."
                            ),
                        )
                    )
                if len({candle.source for candle in selected}) > 1:
                    warnings.append(
                        SnapshotWarning(
                            code="multiple_candle_sources",
                            instrument_id=instrument.instrument_id,
                            message="Selected candles contain multiple source labels.",
                        )
                    )
            warnings.append(
                SnapshotWarning(
                    code="session_completeness_unverified",
                    message=(
                        "Trading-session completeness cannot be checked without "
                        "exchange calendars."
                    ),
                )
            )
            if request.price_basis == PriceBasis.ADJUSTED:
                warnings.append(
                    SnapshotWarning(
                        code="adjusted_history_may_be_revised",
                        message=(
                            "Captured prices are immutable here, but the upstream "
                            "provider may revise adjusted history in future imports."
                        ),
                    )
                )
            manifest = DatasetManifest(
                instrument_ids=request.instrument_ids,
                start=request.start,
                end=request.end,
                interval=request.interval,
                price_basis=request.price_basis,
                instruments=instruments,
                candles=candles,
                imports=imports,
                warnings=warnings,
            )
            manifest_json = canonical_json(manifest.model_dump(mode="json"))
            content_hash = hashlib.sha256(manifest_json.encode("utf-8")).hexdigest()
            created_at = datetime.now(UTC)
            cursor = db.execute(
                """INSERT INTO dataset_snapshots(
                    schema_version, created_at, content_hash, instrument_ids_json,
                    start_date, end_date, interval, price_basis, candle_count,
                    warning_count, manifest_json
                ) VALUES(1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    created_at.isoformat(),
                    content_hash,
                    canonical_json(request.instrument_ids),
                    request.start.isoformat(),
                    request.end.isoformat(),
                    request.interval.value,
                    request.price_basis.value,
                    len(candles),
                    len(warnings),
                    manifest_json,
                ),
            )
            snapshot_id = int(cursor.lastrowid)
        result = self.get_snapshot(snapshot_id)
        assert result is not None
        return result

    def get_snapshot(self, snapshot_id: int) -> DatasetSnapshot | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM dataset_snapshots WHERE snapshot_id=?", (snapshot_id,)
            ).fetchone()
        return self._snapshot_from_row(row) if row else None

    def list_snapshots(self, limit: int = 100) -> list[DatasetSnapshotSummary]:
        with self._connect() as db:
            rows = db.execute(
                """SELECT snapshot_id, created_at, content_hash, instrument_ids_json,
                          start_date, end_date, interval, price_basis, candle_count,
                          warning_count
                   FROM dataset_snapshots ORDER BY snapshot_id DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        result = []
        for row in rows:
            result.append(
                DatasetSnapshotSummary(
                    snapshot_id=row["snapshot_id"],
                    created_at=row["created_at"],
                    content_hash=row["content_hash"],
                    candle_count=row["candle_count"],
                    warning_count=row["warning_count"],
                    instrument_ids=json.loads(row["instrument_ids_json"]),
                    start=row["start_date"],
                    end=row["end_date"],
                    interval=row["interval"],
                    price_basis=row["price_basis"],
                )
            )
        return result

    @staticmethod
    def _run_from_row(row: sqlite3.Row) -> ResearchRunRecord:
        return ResearchRunRecord(
            run_id=row["run_id"],
            snapshot_id=row["snapshot_id"],
            strategy_id=row["strategy_id"],
            strategy_revision=row["strategy_revision"],
            configuration=json.loads(row["configuration_json"]),
            engine_version=row["engine_version"],
            status=row["status"],
            created_at=row["created_at"],
            started_at=row["started_at"],
            completed_at=row["completed_at"],
            warnings=json.loads(row["warnings_json"]),
            validation_results=json.loads(row["validation_results_json"]),
            results=json.loads(row["results_json"])
            if "results_json" in row.keys()
            else {},
        )

    def create_run(self, request: ResearchRunCreate) -> ResearchRunRecord:
        request.validate_json()
        stamp = datetime.now(UTC).isoformat()
        try:
            with self._connect() as db:
                cursor = db.execute(
                    """INSERT INTO research_runs(
                        snapshot_id, strategy_id, strategy_revision, configuration_json,
                        engine_version, status, created_at, warnings_json,
                        validation_results_json, results_json
                    ) VALUES(?, ?, ?, ?, ?, 'created', ?, ?, '{}', '{}')""",
                    (
                        request.snapshot_id,
                        request.strategy_id,
                        request.strategy_revision,
                        canonical_json(request.configuration),
                        request.engine_version,
                        stamp,
                        canonical_json(request.warnings),
                    ),
                )
                run_id = int(cursor.lastrowid)
        except sqlite3.IntegrityError as error:
            raise ResearchResourceNotFound(
                "Snapshot or strategy revision not found"
            ) from error
        return self.get_run(run_id)  # type: ignore[return-value]

    def get_run(self, run_id: int) -> ResearchRunRecord | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM research_runs WHERE run_id=?", (run_id,)
            ).fetchone()
        return self._run_from_row(row) if row else None

    def list_runs(self, limit: int = 100) -> list[ResearchRunRecord]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM research_runs ORDER BY run_id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._run_from_row(row) for row in rows]

    def update_run(
        self, run_id: int, update: ResearchRunStatusUpdate
    ) -> ResearchRunRecord | None:
        stamp = datetime.now(UTC).isoformat()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM research_runs WHERE run_id=?", (run_id,)
            ).fetchone()
            if row is None:
                return None
            current = ResearchRunStatus(row["status"])
            allowed = {
                ResearchRunStatus.CREATED: {
                    ResearchRunStatus.QUEUED,
                    ResearchRunStatus.CANCELLED,
                },
                ResearchRunStatus.QUEUED: {
                    ResearchRunStatus.RUNNING,
                    ResearchRunStatus.FAILED,
                    ResearchRunStatus.CANCELLED,
                },
                ResearchRunStatus.RUNNING: {
                    ResearchRunStatus.RUNNING,
                    ResearchRunStatus.COMPLETED,
                    ResearchRunStatus.FAILED,
                    ResearchRunStatus.CANCELLED,
                },
                ResearchRunStatus.COMPLETED: set(),
                ResearchRunStatus.FAILED: set(),
                ResearchRunStatus.CANCELLED: set(),
            }
            if update.status not in allowed[current]:
                raise InvalidRunTransition(
                    f"Cannot change research run from {current} to {update.status}"
                )
            warnings = json.loads(row["warnings_json"])
            if update.warnings is not None:
                warnings.extend(update.warnings)
            started_at = row["started_at"] or (
                stamp if update.status == ResearchRunStatus.RUNNING else None
            )
            completed_at = (
                stamp
                if update.status
                in {
                    ResearchRunStatus.COMPLETED,
                    ResearchRunStatus.FAILED,
                    ResearchRunStatus.CANCELLED,
                }
                else None
            )
            validation_json = row["validation_results_json"]
            if update.validation_results is not None:
                validation_json = canonical_json(update.validation_results)
            engine_version = update.engine_version or row["engine_version"]
            results_json = row["results_json"] if "results_json" in row.keys() else "{}"
            if update.results is not None:
                results_json = canonical_json(update.results)
            db.execute(
                """UPDATE research_runs SET status=?, started_at=?, completed_at=?,
                   warnings_json=?, validation_results_json=?, engine_version=?,
                   results_json=? WHERE run_id=?""",
                (
                    update.status.value,
                    started_at,
                    completed_at,
                    canonical_json(warnings),
                    validation_json,
                    engine_version,
                    results_json,
                    run_id,
                ),
            )
        return self.get_run(run_id)
