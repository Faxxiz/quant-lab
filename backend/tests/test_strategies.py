import asyncio
import sqlite3

import httpx
import pytest
from pydantic import ValidationError

from backend.api.routes.strategies import get_strategy_store
from backend.data.models import Instrument
from backend.data.storage import SQLiteMarketDataStore
from backend.data.strategies import (
    RuleCondition,
    RuleOperator,
    RuleValue,
    SQLiteStrategyStore,
)
from backend.main import app


def definition():
    group = {
        "logic": "all",
        "conditions": [
            {
                "value": "sma",
                "operator": "crosses_above",
                "threshold": 100,
                "parameters": {"period": 20},
            }
        ],
    }
    return {
        "definition_schema_version": 1,
        "interval": "1d",
        "price_basis": "adjusted",
        "direction": "long",
        "entry": group,
        "exit": group,
    }


def send(method: str, url: str, **kwargs):
    async def perform():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.request(method, url, **kwargs)

    return asyncio.run(perform())


@pytest.fixture
def strategy_client(tmp_path):
    path = tmp_path / "isolated.sqlite"
    SQLiteMarketDataStore(path)
    store = SQLiteStrategyStore(path)

    async def override():
        return store

    app.dependency_overrides[get_strategy_store] = override
    yield store
    app.dependency_overrides.clear()


def test_strategy_rule_validation_rejects_bad_threshold_and_macd_periods():
    with pytest.raises(ValidationError):
        RuleCondition(
            value=RuleValue.RSI,
            operator=RuleOperator.GREATER_THAN,
            threshold=101,
            parameters={"period": 14},
        )
    with pytest.raises(ValidationError):
        RuleCondition(
            value=RuleValue.MACD,
            operator=RuleOperator.GREATER_THAN,
            threshold=0,
            parameters={"fast_period": 26, "slow_period": 12, "signal_period": 9},
        )
    with pytest.raises(ValidationError):
        RuleCondition(
            value=RuleValue.CLOSE,
            operator=RuleOperator.GREATER_THAN,
            threshold=float("inf"),
        )


def test_v2_migration_preserves_market_data_and_provenance(tmp_path):
    path = tmp_path / "migration.sqlite"
    store = SQLiteMarketDataStore(path)
    store.save_instrument(Instrument(symbol="KEEP", provider_symbol="KEEP"))
    with sqlite3.connect(path) as db:
        db.execute("DROP TABLE research_runs")
        db.execute("DROP TABLE dataset_snapshots")
        db.execute("DROP TABLE strategy_revisions")
        db.execute("DROP TABLE strategies")
        db.execute("PRAGMA user_version=1")
    migrated = SQLiteMarketDataStore(path)
    assert migrated.list_instruments()[0].symbol == "KEEP"
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 6
        tables = {
            row[0]
            for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    assert {"strategies", "strategy_revisions", "import_runs", "candles"} <= tables


def test_strategy_api_creates_revises_archives_and_rejects_stale_write(strategy_client):
    created = send(
        "POST",
        "/strategies",
        json={"name": "Test", "description": None, "definition": definition()},
    )
    assert created.status_code == 201
    item = created.json()
    sid = item["strategy_id"]
    assert item["current_revision"] == 1
    updated = send(
        "PUT",
        f"/strategies/{sid}",
        headers={"If-Match": "1"},
        json={"name": "Revised", "description": None, "definition": definition()},
    )
    assert updated.status_code == 200 and updated.json()["current_revision"] == 2
    stale = send(
        "PUT",
        f"/strategies/{sid}",
        headers={"If-Match": "1"},
        json={"name": "Lost update", "description": None, "definition": definition()},
    )
    assert stale.status_code == 409 and stale.json()["detail"]["current_revision"] == 2
    assert send("GET", f"/strategies/{sid}/revisions/1").json()["name"] == "Revised"
    assert len(send("GET", f"/strategies/{sid}/revisions").json()) == 2
    archived = send("DELETE", f"/strategies/{sid}")
    assert archived.json()["status"] == "archived"
    assert len(send("GET", f"/strategies/{sid}/revisions").json()) == 2
    assert send("GET", "/strategies/999").status_code == 404
