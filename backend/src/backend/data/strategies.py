from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from enum import StrEnum
from math import isfinite
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.data.models import CandleInterval, PriceBasis


class StrategyDirection(StrEnum):
    LONG = "long"
    SHORT = "short"
    BOTH = "both"


class StrategyStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class RuleLogic(StrEnum):
    ALL = "all"
    ANY = "any"


class RuleValue(StrEnum):
    CLOSE = "close"
    SMA = "sma"
    EMA = "ema"
    RSI = "rsi"
    MACD = "macd"
    MACD_SIGNAL = "macd_signal"
    MACD_HISTOGRAM = "macd_histogram"


class RuleOperator(StrEnum):
    GREATER_THAN = "greater_than"
    LESS_THAN = "less_than"
    GREATER_THAN_OR_EQUAL = "greater_than_or_equal"
    LESS_THAN_OR_EQUAL = "less_than_or_equal"
    CROSSES_ABOVE = "crosses_above"
    CROSSES_BELOW = "crosses_below"


class RuleCondition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: RuleValue
    operator: RuleOperator
    threshold: float
    parameters: dict[str, int] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_condition(self) -> RuleCondition:
        if isinstance(self.threshold, bool) or not isfinite(self.threshold):
            raise ValueError("threshold must be a finite number")
        allowed = {
            RuleValue.SMA: {"period"},
            RuleValue.EMA: {"period"},
            RuleValue.RSI: {"period"},
            RuleValue.MACD: {"fast_period", "slow_period", "signal_period"},
            RuleValue.MACD_SIGNAL: {"fast_period", "slow_period", "signal_period"},
            RuleValue.MACD_HISTOGRAM: {"fast_period", "slow_period", "signal_period"},
            RuleValue.CLOSE: set(),
        }[self.value]
        if set(self.parameters) != allowed and (allowed or self.parameters):
            raise ValueError(f"parameters must contain exactly: {sorted(allowed)}")
        if any(
            isinstance(v, bool) or not 1 <= v <= 500 for v in self.parameters.values()
        ):
            raise ValueError("indicator periods must be integers from 1 to 500")
        if self.value in {
            RuleValue.MACD,
            RuleValue.MACD_SIGNAL,
            RuleValue.MACD_HISTOGRAM,
        }:
            if self.parameters["fast_period"] >= self.parameters["slow_period"]:
                raise ValueError("fast_period must be less than slow_period")
        if self.value == RuleValue.RSI and not 0 <= self.threshold <= 100:
            raise ValueError("RSI threshold must be between 0 and 100")
        return self


class RuleGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    logic: RuleLogic
    conditions: list[RuleCondition] = Field(min_length=1, max_length=20)


class StrategyDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    definition_schema_version: Literal[1] = 1
    interval: CandleInterval = CandleInterval.DAILY
    price_basis: PriceBasis
    direction: StrategyDirection
    entry: RuleGroup
    exit: RuleGroup


class StrategyInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    definition: StrategyDefinition


class StrategyRecord(BaseModel):
    strategy_id: int
    name: str
    description: str | None
    status: StrategyStatus
    created_at: datetime
    updated_at: datetime
    current_revision: int
    definition: StrategyDefinition


class RevisionSummary(BaseModel):
    revision: int
    definition_schema_version: int
    created_at: datetime


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


class SQLiteStrategyStore:
    """Persistence for immutable strategy definitions and revision history."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    @staticmethod
    def _record(row: sqlite3.Row, definition_json: str) -> StrategyRecord:
        return StrategyRecord(
            strategy_id=row["strategy_id"],
            name=row["name"],
            description=row["description"],
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            current_revision=row["current_revision"],
            definition=StrategyDefinition.model_validate_json(definition_json),
        )

    def list(self) -> list[StrategyRecord]:
        with self._connect() as db:
            rows = db.execute(
                """SELECT s.*, r.definition_json FROM strategies s
                JOIN strategy_revisions r ON r.strategy_id=s.strategy_id
                AND r.revision=s.current_revision
                ORDER BY s.updated_at DESC, s.strategy_id"""
            ).fetchall()
        return [self._record(row, row["definition_json"]) for row in rows]

    def get(
        self, strategy_id: int, revision: int | None = None
    ) -> StrategyRecord | None:
        with self._connect() as db:
            row = db.execute(
                """SELECT s.*, r.definition_json FROM strategies s
                JOIN strategy_revisions r ON r.strategy_id=s.strategy_id
                AND r.revision=COALESCE(?, s.current_revision) WHERE s.strategy_id=?""",
                (revision, strategy_id),
            ).fetchone()
        return self._record(row, row["definition_json"]) if row else None

    def revisions(self, strategy_id: int) -> list[RevisionSummary] | None:
        with self._connect() as db:
            exists = db.execute(
                "SELECT 1 FROM strategies WHERE strategy_id=?", (strategy_id,)
            ).fetchone()
            if not exists:
                return None
            rows = db.execute(
                """SELECT revision, definition_schema_version, created_at
                   FROM strategy_revisions WHERE strategy_id=?
                   ORDER BY revision DESC""",
                (strategy_id,),
            ).fetchall()
        return [RevisionSummary(**dict(row)) for row in rows]

    def create(self, data: StrategyInput) -> StrategyRecord:
        stamp = now_iso()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute(
                """INSERT INTO strategies(
                    name, description, status, current_revision, created_at, updated_at
                ) VALUES(?, ?, 'active', 1, ?, ?)""",
                (data.name, data.description, stamp, stamp),
            )
            sid = cursor.lastrowid
            db.execute(
                "INSERT INTO strategy_revisions VALUES(?, 1, ?, ?, ?)",
                (
                    sid,
                    data.definition.definition_schema_version,
                    data.definition.model_dump_json(),
                    stamp,
                ),
            )
        result = self.get(int(sid))
        assert result
        return result

    def update(
        self, strategy_id: int, expected_revision: int, data: StrategyInput
    ) -> StrategyRecord | None:
        stamp = now_iso()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT current_revision FROM strategies WHERE strategy_id=?",
                (strategy_id,),
            ).fetchone()
            if not row:
                return None
            if row["current_revision"] != expected_revision:
                raise RevisionConflict(row["current_revision"])
            revision = expected_revision + 1
            db.execute(
                "INSERT INTO strategy_revisions VALUES(?, ?, ?, ?, ?)",
                (
                    strategy_id,
                    revision,
                    data.definition.definition_schema_version,
                    data.definition.model_dump_json(),
                    stamp,
                ),
            )
            db.execute(
                """UPDATE strategies SET name=?, description=?, current_revision=?,
                   updated_at=? WHERE strategy_id=?""",
                (data.name, data.description, revision, stamp, strategy_id),
            )
        return self.get(strategy_id)

    def archive(self, strategy_id: int) -> StrategyRecord | None:
        with self._connect() as db:
            db.execute(
                """UPDATE strategies SET status='archived', updated_at=?
                   WHERE strategy_id=?""",
                (now_iso(), strategy_id),
            )
        return self.get(strategy_id)


class RevisionConflict(Exception):
    def __init__(self, current_revision: int) -> None:
        self.current_revision = current_revision
