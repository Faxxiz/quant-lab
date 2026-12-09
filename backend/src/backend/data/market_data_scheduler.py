"""Local, restart-safe daily data checks for instruments used by paper sessions."""

from __future__ import annotations

import threading
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from backend.data.eligibility import experiment_eligibility_reason
from backend.data.importing import import_daily_history
from backend.data.models import CandleInterval, PriceBasis
from backend.data.providers.yfinance_provider import YFinanceProvider
from backend.data.storage import SQLiteMarketDataStore


class MarketDataScheduler:
    """One background worker per local database, with bounded retry/backoff."""

    CHECK_INTERVAL_SECONDS = 4 * 60 * 60
    RETRIES = 3
    _registry_lock = threading.Lock()
    _running_paths: set[str] = set()

    def __init__(self, market: SQLiteMarketDataStore, paper: Any) -> None:
        self.market = market
        self.paper = paper
        self.path = str(Path(market.path).resolve())
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._status: dict[int, dict[str, Any]] = {}
        self._instrument_locks: dict[int, threading.Lock] = {}

    def start(self) -> None:
        with self._registry_lock:
            if self.path in self._running_paths:
                raise RuntimeError("Market-data scheduler already running for database")
            self._running_paths.add(self.path)
        self._thread = threading.Thread(
            target=self._run, name="quant-market-data-scheduler", daemon=True
        )
        try:
            self._thread.start()
        except Exception:
            with self._registry_lock:
                self._running_paths.discard(self.path)
            self._thread = None
            raise

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)
            # Keep ownership registered if a provider call is still blocked.
            # A second worker must not start against the same database.
            if not self._thread.is_alive():
                with self._registry_lock:
                    self._running_paths.discard(self.path)

    def status(self) -> dict[int, dict[str, Any]]:
        with self._lock:
            return {key: value.copy() for key, value in self._status.items()}

    def _publish(self, instrument_id: int, **fields: Any) -> None:
        with self._lock:
            state = self._status.setdefault(instrument_id, {})
            state.update(fields)

    def _run(self) -> None:
        # Run immediately after startup, then at a deliberately low frequency.
        try:
            while not self._stop.is_set():
                try:
                    self._check_active_sessions()
                except Exception as error:
                    self._publish(0, status="error", last_error=str(error))
                self._stop.wait(self.CHECK_INTERVAL_SECONDS)
        finally:
            with self._registry_lock:
                self._running_paths.discard(self.path)

    def _check_active_sessions(self) -> None:
        sessions = [s for s in self.paper.list() if s["status"] == "active"]
        by_instrument: dict[tuple[int, str], list[dict[str, Any]]] = {}
        for session in sessions:
            key = (session["instrument_id"], session["price_basis"])
            by_instrument.setdefault(key, []).append(session)
        for (instrument_id, basis), grouped in by_instrument.items():
            if self._stop.is_set():
                break
            self._check(instrument_id, basis, grouped)

    def _check(
        self, instrument_id: int, basis: str, sessions: list[dict[str, Any]]
    ) -> None:
        lock = self._instrument_locks.setdefault(instrument_id, threading.Lock())
        if not lock.acquire(blocking=False):
            return
        try:
            instrument = self.market.get_instrument(instrument_id)
            if instrument is None:
                raise ValueError(f"Instrument {instrument_id} is unavailable")
            eligibility_error = experiment_eligibility_reason(instrument)
            if eligibility_error:
                self._publish(
                    instrument_id,
                    status="error",
                    last_error=(
                        f"{instrument.symbol} is not eligible: {eligibility_error}"
                    ),
                    retry_count=0,
                )
                return
            provider_keys = [
                item
                for item in instrument.provider_identifiers
                if item.provider_name == "yfinance"
            ]
            if len(provider_keys) > 1:
                raise ValueError(
                    "Instrument has multiple yfinance identifiers; automatic import "
                    "cannot choose one safely"
                )
            if provider_keys:
                instrument = instrument.model_copy(
                    update={"provider_symbol": provider_keys[0].provider_symbol}
                )
            candles = self.market.get_candles(
                instrument_id, CandleInterval.DAILY, price_basis=PriceBasis(basis)
            )
            latest = max(
                (c.session_date for c in candles if c.session_date), default=None
            )
            today = date.today()
            completed_through = today - timedelta(days=1)
            next_check = datetime.now(UTC) + timedelta(
                seconds=self.CHECK_INTERVAL_SECONDS
            )
            previous_imports = self.market.get_imports(
                instrument_id=instrument_id, limit=1
            )
            common = {
                "latest_candle_date": latest.isoformat() if latest else None,
                "next_check_at": next_check.isoformat(),
                "last_success_at": (
                    previous_imports[0].imported_at.isoformat()
                    if previous_imports
                    else None
                ),
            }
            if latest is not None and latest >= completed_through:
                self._publish(
                    instrument_id, **common, status="current", last_error=None
                )
                return
            start = latest + timedelta(days=1) if latest else today - timedelta(days=7)
            self._publish(instrument_id, **common, status="fetching", last_error=None)
            requested_basis = PriceBasis(basis)
            provider = YFinanceProvider(price_basis=requested_basis)
            last_error: Exception | None = None
            for attempt in range(self.RETRIES):
                try:
                    imported = import_daily_history(
                        self.market,
                        provider,
                        instrument,
                        start,
                        completed_through,
                        requested_basis,
                    )
                    imported_latest = max(
                        (
                            c.session_date
                            for c in self.market.get_candles(
                                instrument_id,
                                CandleInterval.DAILY,
                                price_basis=PriceBasis(basis),
                            )
                            if c.session_date
                        ),
                        default=latest,
                    )
                    self._publish(
                        instrument_id,
                        status="current"
                        if imported_latest and imported_latest >= completed_through
                        else "waiting",
                        latest_candle_date=imported_latest.isoformat()
                        if imported_latest
                        else None,
                        last_success_at=imported.imported_at.isoformat(),
                        last_error=None,
                        retry_count=0,
                        next_check_at=(
                            datetime.now(UTC)
                            + timedelta(seconds=self.CHECK_INTERVAL_SECONDS)
                        ).isoformat(),
                    )
                    return
                except Exception as error:
                    last_error = error
                    if attempt + 1 < self.RETRIES:
                        self._publish(
                            instrument_id,
                            status="retrying",
                            last_error=str(error),
                            retry_count=attempt + 1,
                        )
                        self._stop.wait(2**attempt)
            self._publish(
                instrument_id,
                status="error",
                last_error=str(last_error),
                retry_count=self.RETRIES,
                next_check_at=(
                    datetime.now(UTC) + timedelta(seconds=self.CHECK_INTERVAL_SECONDS)
                ).isoformat(),
            )
        finally:
            lock.release()
