"""Persistent lifecycle and single-worker coordination for the local agent."""

from __future__ import annotations

import asyncio
import os
import socket
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

RUNTIME_VERSION = 1
AGENT_STATES = {"stopped", "starting", "running", "paused", "stopping", "error"}


def _now() -> str:
    return datetime.now(UTC).isoformat()


class AgentStore:
    """SQLite state and an atomic database-wide worker ownership record."""

    _registry_lock = threading.Lock()
    _active_owners: dict[str, str] = {}

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS autonomous_agent_state (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    state_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS autonomous_agent_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    state TEXT NOT NULL, operation TEXT NOT NULL,
                    detail TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS autonomous_agent_worker (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    owner TEXT NOT NULL, pid INTEGER NOT NULL, host TEXT NOT NULL,
                    started_at TEXT NOT NULL
                );
            """)
            initial = {
                "state": "stopped",
                "last_transition_at": _now(),
                "started_at": None,
                "stopped_at": None,
                "current_operation": None,
                "last_activity_at": None,
                "last_error": None,
                "runtime_version": RUNTIME_VERSION,
            }
            db.execute(
                "INSERT OR IGNORE INTO autonomous_agent_state VALUES(1,?)",
                (self._dump(initial),),
            )

    @staticmethod
    def _dump(value: dict[str, Any]) -> str:
        import json

        return json.dumps(value, sort_keys=True, separators=(",", ":"))

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        return db

    def get_state(self) -> dict[str, Any]:
        with self._connect() as db:
            import json

            raw = db.execute(
                "SELECT state_json FROM autonomous_agent_state WHERE singleton=1"
            ).fetchone()[0]
            return json.loads(raw)

    def save_state(self, state: dict[str, Any], detail: str) -> dict[str, Any]:
        if state.get("state") not in AGENT_STATES:
            raise ValueError(f"Invalid agent state: {state.get('state')}")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "UPDATE autonomous_agent_state SET state_json=? WHERE singleton=1",
                (self._dump(state),),
            )
            db.execute(
                "INSERT INTO autonomous_agent_events "
                "(state,operation,detail,created_at) VALUES(?,?,?,?)",
                (
                    state["state"],
                    state.get("current_operation") or "Idle",
                    detail,
                    _now(),
                ),
            )
            db.execute(
                """DELETE FROM autonomous_agent_events WHERE event_id NOT IN
                (SELECT event_id FROM autonomous_agent_events
                 ORDER BY event_id DESC LIMIT 500)"""
            )
            db.commit()
        return state

    def transition_if(
        self, expected: str, target: str, updates: dict[str, Any], detail: str
    ) -> dict[str, Any] | None:
        """Apply a worker transition only if no API control changed the state."""
        import json

        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT state_json FROM autonomous_agent_state WHERE singleton=1"
            ).fetchone()
            state = json.loads(row[0])
            if state["state"] != expected:
                db.rollback()
                return None
            state.update(updates, state=target)
            db.execute(
                "UPDATE autonomous_agent_state SET state_json=? WHERE singleton=1",
                (self._dump(state),),
            )
            db.execute(
                "INSERT INTO autonomous_agent_events "
                "(state,operation,detail,created_at) VALUES(?,?,?,?)",
                (target, state.get("current_operation") or "Idle", detail, _now()),
            )
            db.execute(
                """DELETE FROM autonomous_agent_events WHERE event_id NOT IN
                (SELECT event_id FROM autonomous_agent_events
                 ORDER BY event_id DESC LIMIT 500)"""
            )
            db.commit()
            return state

    def record_activity(self, updates: dict[str, Any], detail: str) -> bool:
        return self.transition_if("running", "running", updates, detail) is not None

    @staticmethod
    def _pid_alive(pid: int) -> bool:
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True

    def owner_alive(self) -> bool:
        with self._connect() as db:
            row = db.execute(
                "SELECT owner,pid,host FROM autonomous_agent_worker WHERE singleton=1"
            ).fetchone()
        if row is None:
            return False
        with self._registry_lock:
            if self._active_owners.get(str(self.path)) == row["owner"]:
                return True
        if row["host"] == socket.gethostname() and row["pid"] == os.getpid():
            # A same-process owner not registered here belongs to a dead app lifespan.
            return False
        return self._pid_alive(row["pid"])

    def acquire(self, owner: str) -> bool:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT owner,pid,host FROM autonomous_agent_worker WHERE singleton=1"
            ).fetchone()
            if row:
                with self._registry_lock:
                    registered = self._active_owners.get(str(self.path)) == row["owner"]
                alive = registered or (
                    row["host"] != socket.gethostname()
                    or (row["pid"] != os.getpid() and self._pid_alive(row["pid"]))
                )
                if alive:
                    db.rollback()
                    return False
                db.execute("DELETE FROM autonomous_agent_worker WHERE singleton=1")
            db.execute(
                "INSERT INTO autonomous_agent_worker VALUES(1,?,?,?,?)",
                (owner, os.getpid(), socket.gethostname(), _now()),
            )
            db.commit()
        with self._registry_lock:
            self._active_owners[str(self.path)] = owner
        return True

    def release(self, owner: str) -> None:
        with self._connect() as db:
            db.execute(
                "DELETE FROM autonomous_agent_worker WHERE singleton=1 AND owner=?",
                (owner,),
            )
        with self._registry_lock:
            if self._active_owners.get(str(self.path)) == owner:
                del self._active_owners[str(self.path)]

    def recover(self) -> dict[str, Any]:
        """Mark an interrupted runtime paused; never resume it implicitly."""
        import json

        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT owner,pid,host FROM autonomous_agent_worker WHERE singleton=1"
            ).fetchone()
            if row:
                with self._registry_lock:
                    registered = self._active_owners.get(str(self.path)) == row["owner"]
                alive = registered or (
                    row["host"] != socket.gethostname()
                    or (row["pid"] != os.getpid() and self._pid_alive(row["pid"]))
                )
                if alive:
                    db.rollback()
                    return self.get_state()
                db.execute("DELETE FROM autonomous_agent_worker WHERE singleton=1")
            state_row = db.execute(
                "SELECT state_json FROM autonomous_agent_state WHERE singleton=1"
            ).fetchone()
            state = json.loads(state_row[0])
            if state["state"] in {"starting", "running", "stopping"}:
                state.update(
                    state="paused",
                    last_transition_at=_now(),
                    stopped_at=_now(),
                    current_operation="Restart required; no worker is active.",
                    last_error="Application restarted while the agent was active.",
                )
                db.execute(
                    "UPDATE autonomous_agent_state SET state_json=? WHERE singleton=1",
                    (self._dump(state),),
                )
                db.execute(
                    "INSERT INTO autonomous_agent_events "
                    "(state,operation,detail,created_at) VALUES(?,?,?,?)",
                    (
                        state["state"],
                        state["current_operation"],
                        "Recovered interrupted agent; explicit resume required.",
                        _now(),
                    ),
                )
                db.execute(
                    """DELETE FROM autonomous_agent_events WHERE event_id NOT IN
                    (SELECT event_id FROM autonomous_agent_events
                     ORDER BY event_id DESC LIMIT 500)"""
                )
            db.commit()
        return state

    def events(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT event_id,state,operation,detail,created_at "
                "FROM autonomous_agent_events ORDER BY event_id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(row) for row in reversed(rows)]


class AgentRuntime:
    """Cooperative monitor loop; research and trades are outside this sprint."""

    IDLE_SECONDS = 60

    def __init__(self, store: AgentStore, market: Any, research: Any) -> None:
        self.store, self.market, self.research = store, market, research
        self._task: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()
        self._lock = asyncio.Lock()
        self._owner: str | None = None

    def status(self) -> dict[str, Any]:
        state = self.store.recover()
        state["worker_alive"] = self.store.owner_alive()
        state["activity"] = self.store.events()
        return state

    async def start(self) -> dict[str, Any]:
        async with self._lock:
            current = self.store.recover()
            if current["state"] in {"starting", "running"} and self.store.owner_alive():
                return self.status()
            if current["state"] not in {"stopped", "error"}:
                raise ValueError(
                    f"Cannot start agent while it is {current['state']}; "
                    "use resume or stop"
                )
            owner = str(uuid4())
            if not self.store.acquire(owner):
                raise RuntimeError("Another application instance owns the agent worker")
            self._owner = owner
            now = _now()
            current.update(
                state="starting",
                last_transition_at=now,
                started_at=now,
                stopped_at=None,
                current_operation="Starting agent monitor",
                last_error=None,
                runtime_version=RUNTIME_VERSION,
            )
            self.store.save_state(current, "Agent start requested.")
            self._wake.clear()
            try:
                self._task = asyncio.create_task(
                    self._run(), name="quant-agent-runtime"
                )
            except Exception as error:
                self.store.release(owner)
                current.update(
                    state="error", last_transition_at=_now(), last_error=str(error)
                )
                self.store.save_state(current, "Agent worker failed to start.")
                raise
        await asyncio.sleep(0)
        return self.status()

    async def pause(self) -> dict[str, Any]:
        async with self._lock:
            state = self.store.get_state()
            if state["state"] == "paused":
                return self.status()
            if state["state"] not in {"starting", "running"}:
                raise ValueError(f"Cannot pause agent while it is {state['state']}")
            state.update(
                state="paused",
                last_transition_at=_now(),
                current_operation="Paused by user",
            )
            self.store.save_state(state, "Agent paused.")
            self._wake.set()
        return self.status()

    async def resume(self) -> dict[str, Any]:
        async with self._lock:
            state = self.store.recover()
            if state["state"] == "running" and self.store.owner_alive():
                return self.status()
            if state["state"] != "paused":
                raise ValueError(f"Cannot resume agent while it is {state['state']}")
            if self.store.owner_alive():
                state.update(
                    state="running",
                    last_transition_at=_now(),
                    current_operation="Monitoring local state",
                )
                self.store.save_state(state, "Agent resumed.")
                if self._task is not None and not self._task.done():
                    self._wake.set()
            else:
                owner = str(uuid4())
                if not self.store.acquire(owner):
                    raise RuntimeError(
                        "Another application instance owns the agent worker"
                    )
                self._owner = owner
                state.update(
                    state="starting", last_transition_at=_now(), last_error=None
                )
                self.store.save_state(state, "Agent restart explicitly requested.")
                self._wake.clear()
                self._task = asyncio.create_task(
                    self._run(), name="quant-agent-runtime"
                )
        await asyncio.sleep(0)
        return self.status()

    async def stop(self) -> dict[str, Any]:
        async with self._lock:
            state = self.store.get_state()
            if state["state"] == "stopped":
                return self.status()
            if state["state"] == "stopping":
                return self.status()
            if state["state"] not in {"starting", "running", "paused", "error"}:
                raise ValueError(f"Cannot stop agent while it is {state['state']}")
            state.update(
                state="stopping",
                last_transition_at=_now(),
                current_operation="Stopping agent",
            )
            self.store.save_state(state, "Agent stop requested.")
            self._wake.set()
            task = self._task
        if task is not None:
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=5)
            except TimeoutError:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        elif self.store.owner_alive():
            # A different API instance owns the worker; it will observe the
            # persisted stop request on its next bounded wake interval.
            return self.status()
        else:
            state = self.store.recover()
            state.update(
                state="stopped",
                last_transition_at=_now(),
                stopped_at=_now(),
                current_operation=None,
            )
            self.store.save_state(state, "Agent stopped; no worker was active.")
        state = self.store.get_state()
        if state["state"] == "stopping":
            state.update(
                state="stopped",
                last_transition_at=_now(),
                stopped_at=_now(),
                current_operation=None,
            )
            self.store.save_state(state, "Agent stop completed.")
        return self.status()

    async def notify(self) -> None:
        self._wake.set()

    async def shutdown(self) -> None:
        task = self._task
        if task is None or task.done():
            return
        state = self.store.get_state()
        if state["state"] in {"running", "paused", "starting"}:
            state.update(
                state="stopping",
                last_transition_at=_now(),
                current_operation="Application shutdown",
            )
            self.store.save_state(state, "Application shutdown requested.")
        self._wake.set()
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=5)
        except TimeoutError:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _run(self) -> None:
        try:
            self.store.transition_if(
                "starting",
                "running",
                {
                    "last_transition_at": _now(),
                    "current_operation": (
                        "Inspecting local market data and research records"
                    ),
                },
                "Agent monitor started.",
            )
            while True:
                state = self.store.get_state()
                if state["state"] in {"stopping", "stopped", "error"}:
                    break
                if state["state"] == "paused":
                    self._wake.clear()
                    if self.store.get_state()["state"] != "paused":
                        continue
                    try:
                        await asyncio.wait_for(
                            self._wake.wait(), timeout=self.IDLE_SECONDS
                        )
                    except TimeoutError:
                        pass
                    continue
                try:
                    coverage, runs = await asyncio.to_thread(
                        lambda: (
                            self.market.get_coverage(),
                            self.research.list_runs(20),
                        )
                    )
                    datasets = len(coverage.datasets)
                    latest_run = runs[0].run_id if runs else None
                    active = self.store.record_activity(
                        {
                            "current_operation": (
                                f"Monitoring {datasets} datasets and research history; "
                                "automatic actions are disabled in this sprint."
                            ),
                            "last_activity_at": _now(),
                            "last_error": None,
                            "observed_research_run_id": latest_run,
                        },
                        "Local market-data and research state checked.",
                    )
                    if not active:
                        continue
                except Exception as error:
                    self.store.transition_if(
                        "running",
                        "error",
                        {
                            "last_transition_at": _now(),
                            "current_operation": "Agent monitor failed",
                            "last_error": str(error),
                        },
                        "Agent monitor encountered an error.",
                    )
                    break
                self._wake.clear()
                # Recheck after clearing so a stop/pause signal arriving between
                # the state read and clear cannot be lost.
                state = self.store.get_state()
                if state["state"] != "running":
                    continue
                try:
                    await asyncio.wait_for(self._wake.wait(), timeout=self.IDLE_SECONDS)
                except TimeoutError:
                    pass
        except asyncio.CancelledError:
            raise
        except Exception as error:
            for expected in ("starting", "running"):
                failed = self.store.transition_if(
                    expected,
                    "error",
                    {
                        "last_transition_at": _now(),
                        "current_operation": "Agent worker failed",
                        "last_error": str(error),
                    },
                    "Agent worker failed unexpectedly.",
                )
                if failed is not None:
                    break
        finally:
            owner = self._owner
            if owner:
                self.store.release(owner)
                self._owner = None
            state = self.store.get_state()
            if state["state"] in {"stopping", "running", "starting"}:
                state.update(
                    state="stopped",
                    last_transition_at=_now(),
                    stopped_at=_now(),
                    current_operation=None,
                )
                self.store.save_state(state, "Agent worker stopped.")
