"""Local, deterministic paper portfolios backed by an append-only event ledger."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import UTC, date, datetime
from math import floor, isfinite
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from backend.data.backtesting import ENGINE_VERSION, _group, _series, simulated_fill
from backend.data.models import Candle, PriceBasis
from backend.data.research import canonical_json
from backend.data.strategies import StrategyDefinition


class PaperSessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    research_run_id: int = Field(gt=0)
    candidate_id: str = Field(min_length=1)
    initial_capital: float = Field(gt=0, le=1_000_000_000)
    fee_bps: float = Field(ge=0, le=1000)
    slippage_bps: float = Field(ge=0, lt=10_000)
    max_allocation: float = Field(gt=0, le=1)
    max_exposure: float = Field(gt=0, le=1)


class PaperTradingStore:
    """Persistence and atomic ledger operations for paper sessions."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS paper_sessions (
                    session_id TEXT PRIMARY KEY, strategy_id INTEGER NOT NULL,
                    strategy_revision INTEGER NOT NULL, definition_json TEXT NOT NULL,
                    definition_hash TEXT NOT NULL, instrument_id INTEGER NOT NULL,
                    price_basis TEXT NOT NULL, currency TEXT NOT NULL,
                    initial_capital REAL NOT NULL,
                    cash REAL NOT NULL, fee_bps REAL NOT NULL,
                    slippage_bps REAL NOT NULL,
                    max_allocation REAL NOT NULL, max_exposure REAL NOT NULL,
                    quantity REAL NOT NULL DEFAULT 0,
                    average_entry REAL NOT NULL DEFAULT 0,
                    entry_fee REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL, created_at TEXT NOT NULL,
                    last_date TEXT, last_success_at TEXT, error TEXT,
                    peak_equity REAL NOT NULL, realized_pnl REAL NOT NULL DEFAULT 0,
                    fees REAL NOT NULL DEFAULT 0, slippage REAL NOT NULL DEFAULT 0,
                    engine_version TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS paper_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL REFERENCES paper_sessions(session_id),
                    candle_date TEXT, event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(session_id, candle_date, event_type)
                );
                CREATE TABLE IF NOT EXISTS paper_equity (
                    session_id TEXT NOT NULL REFERENCES paper_sessions(session_id),
                    candle_date TEXT NOT NULL, cash REAL NOT NULL,
                    quantity REAL NOT NULL,
                    mark_price REAL NOT NULL, equity REAL NOT NULL,
                    drawdown REAL NOT NULL,
                    PRIMARY KEY(session_id, candle_date)
                );
                CREATE TABLE IF NOT EXISTS paper_lock (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    owner TEXT NOT NULL
                );
            """)
            columns = {
                row[1] for row in db.execute("PRAGMA table_info(paper_sessions)")
            }
            if "entry_fee" not in columns:
                db.execute(
                    "ALTER TABLE paper_sessions ADD COLUMN entry_fee REAL NOT NULL DEFAULT 0"  # noqa: E501
                )
            if "currency" not in columns:
                db.execute(
                    "ALTER TABLE paper_sessions ADD COLUMN currency TEXT NOT NULL DEFAULT 'UNKNOWN'"  # noqa: E501
                )

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA journal_mode=WAL")
        return db

    def create(
        self,
        data: PaperSessionCreate,
        candidate: dict[str, Any],
        definition: StrategyDefinition,
        instrument_id: int,
        price_basis: PriceBasis,
        currency: str,
        strategy_id: int,
        revision: int,
        last_existing_candle: date | None,
    ) -> dict[str, Any]:
        if not isfinite(data.initial_capital):
            raise ValueError("Initial capital must be finite")
        definition_json = canonical_json(definition.model_dump(mode="json"))
        digest = hashlib.sha256(definition_json.encode()).hexdigest()
        session_id = str(uuid4())
        now = datetime.now(UTC).isoformat()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """INSERT INTO paper_sessions
              (session_id,strategy_id,strategy_revision,definition_json,definition_hash,
                instrument_id,price_basis,currency,initial_capital,cash,fee_bps,slippage_bps,
               max_allocation,max_exposure,status,created_at,last_date,peak_equity,engine_version)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,'active',?,?,?,?)""",
                (
                    session_id,
                    strategy_id,
                    revision,
                    definition_json,
                    digest,
                    instrument_id,
                    price_basis.value,
                    currency,
                    data.initial_capital,
                    data.initial_capital,
                    data.fee_bps,
                    data.slippage_bps,
                    data.max_allocation,
                    data.max_exposure,
                    now,
                    last_existing_candle.isoformat() if last_existing_candle else None,
                    data.initial_capital,
                    ENGINE_VERSION,
                ),
            )
            db.execute(
                "INSERT INTO paper_events(session_id,event_type,payload_json,created_at) VALUES(?,?,?,?)",  # noqa: E501
                (
                    session_id,
                    "session_started",
                    canonical_json({"candidate": candidate, "definition_hash": digest}),
                    now,
                ),
            )
            db.commit()
        return self.get(session_id)

    def get(self, session_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM paper_sessions WHERE session_id=?", (session_id,)
            ).fetchone()
            if not row:
                return None
            data = dict(row)
            data["events"] = [
                dict(e) | {"payload": json.loads(e["payload_json"])}
                for e in db.execute(
                    "SELECT * FROM paper_events WHERE session_id=? ORDER BY event_id",
                    (session_id,),
                )
            ]
            data["equity_curve"] = [
                dict(e)
                for e in db.execute(
                    "SELECT * FROM paper_equity WHERE session_id=? ORDER BY candle_date",  # noqa: E501
                    (session_id,),
                )
            ]
            data["equity"] = data["cash"] + data["quantity"] * (
                data["equity_curve"][-1]["mark_price"] if data["equity_curve"] else 0
            )
            data["unrealized_pnl"] = (
                data["quantity"]
                * (
                    (
                        data["equity_curve"][-1]["mark_price"]
                        if data["equity_curve"]
                        else data["average_entry"]
                    )
                    - data["average_entry"]
                )
                - data["entry_fee"]
                if data["quantity"]
                else 0
            )
            data["pending_orders"] = [
                e["payload"] | {"date": e["candle_date"]}
                for e in data["events"]
                if e["event_type"] == "order_placed"
                and e["payload"].get("status") == "pending_next_open"
                and not any(
                    f["event_type"]
                    == (
                        "fill_buy" if e["payload"].get("side") == "buy" else "fill_sell"
                    )
                    and f["candle_date"] > e["candle_date"]
                    for f in data["events"]
                )
            ]
            data["drawdown"] = min(
                (e["drawdown"] for e in data["equity_curve"]), default=0
            )
            return data

    def list(self) -> list[dict[str, Any]]:
        with self._connect() as db:
            ids = [
                r[0]
                for r in db.execute(
                    "SELECT session_id FROM paper_sessions ORDER BY created_at DESC"
                )
            ]
        return [self.get(i) for i in ids]  # type: ignore[misc]

    def transition(self, session_id: str, action: str) -> dict[str, Any] | None:
        allowed = {
            "pause": {"active": "paused"},
            "resume": {"paused": "active"},
            "stop": {"active": "stopped", "paused": "stopped", "error": "stopped"},
        }
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT status FROM paper_sessions WHERE session_id=?", (session_id,)
            ).fetchone()
            if row is None:
                return None
            target = allowed[action].get(row[0])
            if not target:
                raise ValueError(f"Cannot {action} a {row[0]} session")
            now = datetime.now(UTC).isoformat()
            db.execute(
                "UPDATE paper_sessions SET status=?,error=NULL WHERE session_id=?",
                (target, session_id),
            )
            db.execute(
                "INSERT INTO paper_events(session_id,event_type,payload_json,created_at) VALUES(?,?,?,?)",  # noqa: E501
                (session_id, f"session_{target}", "{}", now),
            )
            db.commit()
        return self.get(session_id)

    def mark_error(self, session_id: str, message: str) -> None:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "UPDATE paper_sessions SET status='error',error=? WHERE session_id=? AND status='active'",  # noqa: E501
                (message, session_id),
            )
            self._event(db, session_id, None, "processing_error", {"message": message})
            db.commit()

    def process(
        self, session_id: str, candles: list[Candle], definition: StrategyDefinition
    ) -> None:
        """Process chronological unseen bars with an atomic checkpoint and ledger."""
        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM paper_lock WHERE singleton=1").fetchone():
                db.rollback()
                return
            db.execute("INSERT INTO paper_lock VALUES(1,?)", (session_id,))
            try:
                row = db.execute(
                    "SELECT * FROM paper_sessions WHERE session_id=?", (session_id,)
                ).fetchone()
                if row is None or row["status"] != "active":
                    db.rollback()
                    return
                self._reconcile(db, row)
                unseen = sorted(
                    [
                        c
                        for c in candles
                        if c.session_date
                        and (
                            row["last_date"] is None
                            or c.session_date.isoformat() > row["last_date"]
                        )
                    ],
                    key=lambda c: c.session_date,
                )
                history = sorted(
                    [
                        c
                        for c in candles
                        if c.session_date
                        and (
                            row["last_date"] is None
                            or c.session_date.isoformat() <= row["last_date"]
                        )
                    ]
                    + unseen,
                    key=lambda c: c.session_date,
                )
                # Indicator warm-up uses history, while only unseen candles change the ledger.  # noqa: E501
                entry = [_series(history, c) for c in definition.entry.conditions]
                exit_ = [_series(history, c) for c in definition.exit.conditions]
                fee_rate = row["fee_bps"] / 10000
                slip_rate = row["slippage_bps"] / 10000
                for candle in unseen:
                    day = candle.session_date
                    assert day is not None
                    i = history.index(candle)
                    cash = row["cash"]
                    qty = row["quantity"]
                    avg = row["average_entry"]
                    entry_fee = row["entry_fee"]
                    if not all(
                        isfinite(x) and x > 0 for x in (candle.open, candle.close)
                    ):
                        raise ValueError("Invalid market price blocks execution")
                    # A prior close signal enters/exits at this candle's open.
                    prior_i = i - 1
                    prior_entry = (
                        _group(definition.entry, entry, prior_i)
                        if prior_i >= 0
                        else None
                    )
                    prior_exit = (
                        _group(definition.exit, exit_, prior_i)
                        if prior_i >= 0
                        else None
                    )
                    if qty == 0 and prior_entry is True:
                        px = candle.open * (1 + slip_rate)
                        allocation = min(
                            cash * row["max_allocation"], cash * row["max_exposure"]
                        )
                        new_qty = (
                            floor((allocation / (px * (1 + fee_rate))) * 1_000_000)
                            / 1_000_000
                        )
                        if new_qty > 0:
                            fill = simulated_fill(
                                "buy", candle.open, new_qty, fee_rate, slip_rate
                            )
                            px, fee, slip = fill.price, fill.fee, fill.slippage
                            cash += fill.cash_delta
                            qty = new_qty
                            avg = px
                            entry_fee = fee
                            row = dict(row)
                            row["fees"] += fee
                            row["slippage"] += slip
                            self._event(
                                db,
                                session_id,
                                day,
                                "fill_buy",
                                {
                                    "quantity": qty,
                                    "price": px,
                                    "fee": fee,
                                    "slippage": slip,
                                },
                            )
                            self._event(
                                db,
                                session_id,
                                day,
                                "cash_movement",
                                {
                                    "amount": -(new_qty * px + fee),
                                    "cash_after": cash,
                                    "reason": "buy_fill",
                                },
                            )
                    elif qty > 0 and prior_exit is True:
                        fill = simulated_fill(
                            "sell", candle.open, qty, fee_rate, slip_rate
                        )
                        px, fee, slip = fill.price, fill.fee, fill.slippage
                        pnl = qty * (px - avg) - entry_fee - fee
                        cash += fill.cash_delta
                        row = dict(row)
                        row["realized_pnl"] += pnl
                        row["fees"] += fee
                        row["slippage"] += slip
                        self._event(
                            db,
                            session_id,
                            day,
                            "fill_sell",
                            {
                                "quantity": qty,
                                "price": px,
                                "fee": fee,
                                "slippage": slip,
                                "realized_pnl": pnl,
                            },
                        )
                        self._event(
                            db,
                            session_id,
                            day,
                            "cash_movement",
                            {
                                "amount": qty * px - fee,
                                "cash_after": cash,
                                "reason": "sell_fill",
                            },
                        )
                        qty = 0
                        avg = 0
                        entry_fee = 0
                    equity = cash + qty * candle.close
                    peak = max(row["peak_equity"], equity)
                    if cash < -1e-8 or qty < 0 or not isfinite(equity):
                        raise ArithmeticError("Paper accounting reconciliation failed")
                    db.execute(
                        "INSERT INTO paper_equity VALUES(?,?,?,?,?,?,?)",
                        (
                            session_id,
                            day.isoformat(),
                            cash,
                            qty,
                            candle.close,
                            equity,
                            equity / peak - 1 if peak else 0,
                        ),
                    )
                    self._event(
                        db,
                        session_id,
                        day,
                        "candle_processed",
                        {"close": candle.close, "equity": equity},
                    )
                    entry_signal = _group(definition.entry, entry, i)
                    exit_signal = _group(definition.exit, exit_, i)
                    signal = (
                        "buy"
                        if qty == 0 and entry_signal is True
                        else "sell"
                        if qty > 0 and exit_signal is True
                        else None
                    )
                    if signal:
                        self._event(
                            db, session_id, day, "signal_generated", {"side": signal}
                        )
                        self._event(
                            db,
                            session_id,
                            day,
                            "order_placed",
                            {"side": signal, "status": "pending_next_open"},
                        )
                    db.execute(
                        "UPDATE paper_sessions SET cash=?,quantity=?,average_entry=?,entry_fee=?,last_date=?,last_success_at=?,peak_equity=?,realized_pnl=?,fees=?,slippage=?,error=NULL WHERE session_id=?",  # noqa: E501
                        (
                            cash,
                            qty,
                            avg,
                            entry_fee,
                            day.isoformat(),
                            datetime.now(UTC).isoformat(),
                            peak,
                            row["realized_pnl"],
                            row["fees"],
                            row["slippage"],
                            session_id,
                        ),
                    )
                    row = db.execute(
                        "SELECT * FROM paper_sessions WHERE session_id=?", (session_id,)
                    ).fetchone()
                db.execute("DELETE FROM paper_lock WHERE singleton=1")
                db.commit()
            except Exception as error:
                db.rollback()
                with self._connect() as error_db:
                    error_db.execute(
                        "UPDATE paper_sessions SET status='error',error=? WHERE session_id=? AND status='active'",  # noqa: E501
                        (str(error), session_id),
                    )
                    self._event(
                        error_db,
                        session_id,
                        None,
                        "processing_error",
                        {"message": str(error)},
                    )
                raise

    @staticmethod
    def _reconcile(db: sqlite3.Connection, session: sqlite3.Row) -> None:
        cash = session["initial_capital"]
        quantity = 0.0
        average_entry = 0.0
        entry_fee = 0.0
        realized = fees = slippage = 0.0
        fills = db.execute(
            "SELECT event_type,payload_json FROM paper_events "
            "WHERE session_id=? AND event_type IN ('fill_buy','fill_sell') "
            "ORDER BY event_id",
            (session["session_id"],),
        )
        for fill in fills:
            payload = json.loads(fill["payload_json"])
            amount = payload["quantity"] * payload["price"]
            fees += payload["fee"]
            slippage += payload["slippage"]
            if fill["event_type"] == "fill_buy":
                if quantity != 0:
                    raise ArithmeticError("Ledger contains a pyramiding buy")
                cash -= amount + payload["fee"]
                quantity = payload["quantity"]
                average_entry = payload["price"]
                entry_fee = payload["fee"]
            else:
                if quantity <= 0 or payload["quantity"] != quantity:
                    raise ArithmeticError(
                        "Ledger sell does not match the open position"
                    )
                expected_pnl = (
                    amount - quantity * average_entry - entry_fee - payload["fee"]
                )
                if abs(payload["realized_pnl"] - expected_pnl) > 1e-7:
                    raise ArithmeticError("Ledger realized P&L does not reconcile")
                cash += amount - payload["fee"]
                realized += payload["realized_pnl"]
                quantity = average_entry = entry_fee = 0.0
        reconciled = {
            "cash": cash,
            "quantity": quantity,
            "average_entry": average_entry,
            "entry_fee": entry_fee,
            "realized_pnl": realized,
            "fees": fees,
            "slippage": slippage,
        }
        for field, expected in reconciled.items():
            if abs(session[field] - expected) > 1e-7:
                raise ArithmeticError(f"Accounting reconciliation failed for {field}")

    @staticmethod
    def _event(
        db: sqlite3.Connection,
        session_id: str,
        day: date | None,
        kind: str,
        payload: dict[str, Any],
    ) -> None:
        db.execute(
            "INSERT OR IGNORE INTO paper_events(session_id,candle_date,event_type,payload_json,created_at) VALUES(?,?,?,?,?)",  # noqa: E501
            (
                session_id,
                day.isoformat() if day else None,
                kind,
                canonical_json(payload),
                datetime.now(UTC).isoformat(),
            ),
        )
