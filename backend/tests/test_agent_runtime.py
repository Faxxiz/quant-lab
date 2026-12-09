import asyncio
import socket
import sqlite3

import httpx
import pytest
from fastapi import FastAPI

from backend.api.routes.agent import router
from backend.data.agent_runtime import AgentRuntime, AgentStore
from backend.main import app, lifespan


class Market:
    def __init__(self):
        self.calls = 0

    def get_coverage(self):
        self.calls += 1
        return type("Coverage", (), {"datasets": []})()


class Research:
    def list_runs(self, _limit):
        return []


def test_agent_lifecycle_idempotence_and_control(tmp_path):
    async def exercise():
        store = AgentStore(tmp_path / "agent.sqlite")
        runtime = AgentRuntime(store, Market(), Research())
        assert runtime.status()["state"] == "stopped"
        assert (await runtime.start())["state"] == "running"
        assert (await runtime.start())["worker_alive"] is True
        assert (await runtime.pause())["state"] == "paused"
        assert (await runtime.pause())["state"] == "paused"
        assert (await runtime.resume())["state"] == "running"
        assert (await runtime.stop())["state"] == "stopped"
        assert runtime.status()["worker_alive"] is False

    asyncio.run(exercise())


def test_shared_database_prevents_competing_worker_and_recovers_restart(tmp_path):
    async def exercise():
        path = tmp_path / "shared.sqlite"
        first = AgentRuntime(AgentStore(path), Market(), Research())
        first.IDLE_SECONDS = 0.02
        second_store = AgentStore(path)
        second = AgentRuntime(second_store, Market(), Research())
        await first.start()
        assert second.status()["worker_alive"] is True
        assert (await second.start())["worker_alive"] is True
        assert second._task is None
        assert (await second.pause())["state"] == "paused"
        assert (await second.resume())["state"] == "running"
        assert (await second.stop())["state"] == "stopping"
        for _ in range(50):
            if first.status()["state"] == "stopped":
                break
            await asyncio.sleep(0.01)
        assert first.status()["state"] == "stopped"
        await first.shutdown()

        # A persisted active state and a dead process owner recover paused.
        state = second_store.get_state()
        state.update(state="running", current_operation="Was running")
        second_store.save_state(state, "Test crash state")
        with sqlite3.connect(path) as db:
            db.execute(
                "INSERT OR REPLACE INTO autonomous_agent_worker VALUES(1,?,?,?,?)",
                (
                    "crashed-owner",
                    2**30,
                    socket.gethostname(),
                    "2026-01-01T00:00:00+00:00",
                ),
            )
        recovered = second_store.recover()
        assert recovered["state"] == "paused"
        assert "Restart required" in recovered["current_operation"]
        assert second_store.owner_alive() is False
        assert (await second.resume())["state"] == "running"
        await second.stop()

    asyncio.run(exercise())


def test_worker_errors_are_persisted_and_release_ownership(tmp_path):
    class BrokenMarket:
        def get_coverage(self):
            raise RuntimeError("coverage unavailable")

    async def exercise():
        store = AgentStore(tmp_path / "agent.sqlite")
        runtime = AgentRuntime(store, BrokenMarket(), Research())
        await runtime.start()
        for _ in range(50):
            if runtime.status()["state"] == "error":
                break
            await asyncio.sleep(0.01)
        state = runtime.status()
        assert state["state"] == "error"
        assert state["last_error"] == "coverage unavailable"
        assert state["worker_alive"] is False

    asyncio.run(exercise())


def test_monitor_idle_wait_is_interruptible_and_does_not_trade(tmp_path):
    market = Market()
    market.sessions_created = 0

    async def exercise():
        store = AgentStore(tmp_path / "agent.sqlite")
        runtime = AgentRuntime(store, market, Research())
        runtime.IDLE_SECONDS = 30
        await runtime.start()
        await asyncio.sleep(0.02)
        assert market.calls == 1
        await runtime.stop()
        assert market.calls == 1
        assert market.sessions_created == 0

    asyncio.run(exercise())


def test_worker_acquisition_rejects_live_owner(tmp_path):
    store = AgentStore(tmp_path / "agent.sqlite")
    owner = "owner-1"
    assert store.acquire(owner)
    other_store = AgentStore(tmp_path / "agent.sqlite")
    assert other_store.acquire("owner-2") is False
    assert other_store.owner_alive()
    store.release(owner)
    assert other_store.acquire("owner-2")
    other_store.release("owner-2")


def test_agent_lifecycle_http_contract(tmp_path):
    app = FastAPI()
    app.include_router(router)
    app.state.agent_runtime = AgentRuntime(
        AgentStore(tmp_path / "agent.sqlite"), Market(), Research()
    )

    async def exercise():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://agent-test"
        ) as client:
            status = await client.get("/agent")
            assert status.status_code == 200
            assert status.json()["worker_alive"] is False
            assert (await client.post("/agent/pause")).status_code == 409
            assert (await client.post("/agent/start")).status_code == 200
            assert (await client.post("/agent/start")).status_code == 200
            assert (await client.post("/agent/pause")).json()["state"] == "paused"
            assert (await client.post("/agent/resume")).json()["state"] == "running"
            assert (await client.post("/agent/stop")).json()["state"] == "stopped"

    asyncio.run(exercise())


def test_worker_start_failure_does_not_claim_running(tmp_path):
    async def exercise():
        store = AgentStore(tmp_path / "agent.sqlite")
        store.acquire = lambda _owner: False
        runtime = AgentRuntime(store, Market(), Research())
        with pytest.raises(RuntimeError, match="owns the agent"):
            await runtime.start()
        assert runtime.status()["state"] == "stopped"
        assert runtime.status()["worker_alive"] is False

    asyncio.run(exercise())


def test_application_restart_requires_explicit_start_and_creates_no_sessions(
    tmp_path, monkeypatch
):
    path = tmp_path / "app.sqlite"
    monkeypatch.setenv("QUANT_LAB_DATABASE_PATH", str(path))

    async def exercise():
        async with lifespan(app):
            runtime = app.state.agent_runtime
            assert runtime.status()["state"] == "stopped"
            assert runtime.status()["worker_alive"] is False
            await runtime.start()
            await asyncio.sleep(0.02)
        recovered = AgentStore(path).get_state()
        assert recovered["state"] == "stopped"
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT COUNT(*) FROM paper_sessions").fetchone()[0] == 0

        # A simulated crash is recovered paused, never resumed by startup.
        with sqlite3.connect(path) as db:
            state = AgentStore(path).get_state()
            state.update(state="running", current_operation="Was active")
            AgentStore(path).save_state(state, "Simulated crash")
            db.execute(
                "INSERT OR REPLACE INTO autonomous_agent_worker VALUES(1,?,?,?,?)",
                ("crashed", 2**30, socket.gethostname(), "old"),
            )
        async with lifespan(app):
            assert app.state.agent_runtime.status()["state"] == "paused"
            assert app.state.agent_runtime.status()["worker_alive"] is False
            assert app.state.paper_trading_store.list() == []

    asyncio.run(exercise())
