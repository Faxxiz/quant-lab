from datetime import date, timedelta

import pytest

from backend.data.market_data_scheduler import MarketDataScheduler
from backend.data.models import (
    AssetType,
    Candle,
    CandleInterval,
    Instrument,
    PriceBasis,
)
from backend.data.paper_trading import PaperTradingStore
from backend.data.storage import SQLiteMarketDataStore


class FakeProvider:
    name = "yfinance"

    def __init__(self, candles=None, error=None):
        self.candles = candles or []
        self.error = error
        self.calls = 0

    def request_parameters(self, instrument, interval, start, end):
        return {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "interval": interval.value,
        }

    def fetch_history(self, instrument, interval, start, end):
        self.calls += 1
        if self.error:
            raise self.error
        return self.candles


def candle(day, symbol="SYN", close=101):
    return Candle(
        symbol=symbol,
        interval=CandleInterval.DAILY,
        session_date=day,
        open=close,
        high=close,
        low=close,
        close=close,
        volume=100,
        source="yfinance",
        price_basis=PriceBasis.ADJUSTED,
    )


def test_scheduler_imports_once_and_preserves_provenance(tmp_path, monkeypatch):
    market = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    instrument_id = market.save_instrument(
        Instrument(symbol="SYN", provider_symbol="SYN", exchange="NYQ", currency="USD")
    )
    completed_date = date.today() - timedelta(days=2)
    market.save_candles([candle(completed_date)])
    paper = PaperTradingStore(tmp_path / "market.sqlite")
    scheduler = MarketDataScheduler(market, paper)
    provider = FakeProvider([candle(date.today() - timedelta(days=1))])
    monkeypatch.setattr(
        "backend.data.market_data_scheduler.YFinanceProvider",
        lambda **_kwargs: provider,
    )

    sessions = [{"session_id": "one"}, {"session_id": "two"}]
    scheduler._check(instrument_id, "adjusted", sessions)
    scheduler._check(instrument_id, "adjusted", sessions)

    assert provider.calls == 1
    imported = market.get_imports(instrument_id=instrument_id)
    assert len(imported) == 1
    assert imported[0].candles_inserted == 1
    assert imported[0].provider_parameters["provider_name"] == "yfinance"
    assert market.get_candles(instrument_id, CandleInterval.DAILY)[
        -1
    ].session_date == date.today() - timedelta(days=1)

    recovered = MarketDataScheduler(market, paper)
    recovered._check(instrument_id, "adjusted", sessions)
    assert provider.calls == 1
    assert recovered.status()[instrument_id]["status"] == "current"
    assert recovered.status()[instrument_id]["last_success_at"]


def test_scheduler_retries_bounded_provider_failure(tmp_path, monkeypatch):
    market = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    instrument_id = market.save_instrument(
        Instrument(symbol="SYN", provider_symbol="SYN", exchange="NYQ", currency="USD")
    )
    market.save_candles([candle(date.today() - timedelta(days=2))])
    scheduler = MarketDataScheduler(
        market, PaperTradingStore(tmp_path / "market.sqlite")
    )
    provider = FakeProvider(error=TimeoutError("provider timeout"))
    monkeypatch.setattr(
        "backend.data.market_data_scheduler.YFinanceProvider",
        lambda **_kwargs: provider,
    )
    monkeypatch.setattr(scheduler, "RETRIES", 2)
    monkeypatch.setattr(scheduler._stop, "wait", lambda _delay: False)

    scheduler._check(instrument_id, "adjusted", [{"session_id": "one"}])

    assert provider.calls == 2
    status = scheduler.status()[instrument_id]
    assert status["status"] == "error"
    assert status["retry_count"] == 2
    assert "timeout" in status["last_error"]
    assert market.get_imports(instrument_id=instrument_id) == []


def test_scheduler_backs_off_on_rate_limit(tmp_path, monkeypatch):
    market = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    instrument_id = market.save_instrument(
        Instrument(symbol="SYN", provider_symbol="SYN", exchange="NYQ", currency="USD")
    )
    market.save_candles([candle(date.today() - timedelta(days=2))])
    scheduler = MarketDataScheduler(
        market, PaperTradingStore(tmp_path / "market.sqlite")
    )
    provider = FakeProvider(error=RuntimeError("429 rate limit"))
    monkeypatch.setattr(
        "backend.data.market_data_scheduler.YFinanceProvider",
        lambda **_kwargs: provider,
    )
    waits = []
    monkeypatch.setattr(scheduler._stop, "wait", lambda delay: waits.append(delay))

    scheduler._check(instrument_id, "adjusted", [{"session_id": "one"}])

    assert provider.calls == 3
    assert waits == [1, 2]
    assert scheduler.status()[instrument_id]["status"] == "error"


def test_scheduler_rejects_invalid_provider_rows_without_saving(tmp_path, monkeypatch):
    market = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    instrument_id = market.save_instrument(
        Instrument(symbol="SYN", provider_symbol="SYN", exchange="NYQ", currency="USD")
    )
    market.save_candles([candle(date.today() - timedelta(days=2))])
    scheduler = MarketDataScheduler(
        market, PaperTradingStore(tmp_path / "market.sqlite")
    )
    provider = FakeProvider([candle(date.today() - timedelta(days=1), symbol="OTHER")])
    monkeypatch.setattr(
        "backend.data.market_data_scheduler.YFinanceProvider",
        lambda **_kwargs: provider,
    )
    monkeypatch.setattr(scheduler, "RETRIES", 1)

    scheduler._check(instrument_id, "adjusted", [{"session_id": "one"}])

    assert scheduler.status()[instrument_id]["status"] == "error"
    assert market.get_imports(instrument_id=instrument_id) == []


def test_scheduler_skips_unsupported_active_instrument(tmp_path, monkeypatch):
    market = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    instrument_id = market.save_instrument(
        Instrument(
            symbol="COIN",
            provider_symbol="COIN",
            asset_type=AssetType.CRYPTO,
            exchange="CCC",
            currency="USD",
        )
    )
    scheduler = MarketDataScheduler(
        market, PaperTradingStore(tmp_path / "market.sqlite")
    )
    provider = FakeProvider([candle(date.today() - timedelta(days=1), "COIN")])
    monkeypatch.setattr(
        "backend.data.market_data_scheduler.YFinanceProvider",
        lambda **_kwargs: provider,
    )

    scheduler._check(instrument_id, "adjusted", [{"session_id": "legacy"}])

    assert provider.calls == 0
    assert "Only equities and ETFs" in scheduler.status()[instrument_id]["last_error"]


def test_discovery_deduplicates_sessions_sharing_instrument(tmp_path, monkeypatch):
    market = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    paper = PaperTradingStore(tmp_path / "market.sqlite")
    scheduler = MarketDataScheduler(market, paper)
    instrument_id = market.save_instrument(
        Instrument(symbol="SYN", provider_symbol="SYN")
    )

    def session(status):
        return {
            "status": status,
            "instrument_id": instrument_id,
            "price_basis": "adjusted",
        }

    monkeypatch.setattr(
        paper,
        "list",
        lambda: [session("active"), session("active"), session("paused")],
    )
    calls = []
    monkeypatch.setattr(scheduler, "_check", lambda *args: calls.append(args))

    scheduler._check_active_sessions()

    assert len(calls) == 1
    assert len(calls[0][2]) == 2


def test_scheduler_prevents_duplicate_instance_and_stops_cleanly(tmp_path, monkeypatch):
    market = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    first = MarketDataScheduler(market, PaperTradingStore(tmp_path / "market.sqlite"))
    second = MarketDataScheduler(market, PaperTradingStore(tmp_path / "market.sqlite"))
    monkeypatch.setattr(first, "CHECK_INTERVAL_SECONDS", 60)
    first.start()
    try:
        with pytest.raises(RuntimeError, match="already running"):
            second.start()
    finally:
        first.stop()

    second.start()
    second.stop()


def test_scheduler_keeps_database_claim_when_stop_times_out(tmp_path, monkeypatch):
    market = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    first = MarketDataScheduler(market, PaperTradingStore(tmp_path / "market.sqlite"))
    second = MarketDataScheduler(market, PaperTradingStore(tmp_path / "market.sqlite"))

    class StuckThread:
        def join(self, timeout):
            assert timeout == 10

        def is_alive(self):
            return True

    first._thread = StuckThread()
    with first._registry_lock:
        first._running_paths.add(first.path)

    first.stop()

    with pytest.raises(RuntimeError, match="already running"):
        second.start()

    with first._registry_lock:
        first._running_paths.discard(first.path)
