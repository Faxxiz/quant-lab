from datetime import date
from types import SimpleNamespace

import pytest

from backend.data.models import CandleInterval, Instrument, PriceBasis


class HistoryRows:
    def __init__(self, rows):
        self.rows = rows

    def iterrows(self):
        return iter(self.rows)


def test_yfinance_provider_maps_daily_history_and_inclusive_dates(
    monkeypatch,
) -> None:
    requested = {}
    timestamp = SimpleNamespace(date=lambda: date(2026, 1, 2))
    history = HistoryRows(
        [(timestamp, {"Open": 10, "High": 12, "Low": 9, "Close": 11, "Volume": 5})]
    )

    class Ticker:
        def __init__(self, symbol):
            requested["symbol"] = symbol

        def history(self, **kwargs):
            requested.update(kwargs)
            return history

    import backend.data.providers.yfinance_provider as provider_module

    monkeypatch.setattr(provider_module.yf, "Ticker", Ticker)

    candles = provider_module.YFinanceProvider().fetch_history(
        Instrument(symbol="TEST", provider_symbol="TEST.US"),
        interval=CandleInterval.DAILY,
        start=date(2026, 1, 1),
        end=date(2026, 1, 5),
    )

    assert requested["symbol"] == "TEST.US"
    assert requested["start"] == "2026-01-01"
    assert requested["end"] == "2026-01-06"
    assert requested["auto_adjust"] is True
    assert requested["actions"] is False
    assert requested["raise_errors"] is True
    assert candles[0].session_date == date(2026, 1, 2)
    assert candles[0].close == 11
    assert candles[0].price_basis == "adjusted"


def test_yfinance_provider_rejects_missing_applicable_volume(monkeypatch) -> None:
    timestamp = SimpleNamespace(date=lambda: date(2026, 1, 2))
    history = HistoryRows(
        [(timestamp, {"Open": 10, "High": 12, "Low": 9, "Close": 11, "Volume": None})]
    )

    class Ticker:
        def __init__(self, symbol):
            pass

        def history(self, **kwargs):
            return history

    import backend.data.providers.yfinance_provider as provider_module

    monkeypatch.setattr(provider_module.yf, "Ticker", Ticker)

    with pytest.raises(ValueError, match="volume"):
        provider_module.YFinanceProvider().fetch_history(
            Instrument(symbol="TEST", provider_symbol="TEST"),
            interval=CandleInterval.DAILY,
            start=date(2026, 1, 1),
            end=date(2026, 1, 5),
        )


def test_yfinance_provider_can_request_unadjusted_daily_prices(monkeypatch) -> None:
    requested = {}
    timestamp = SimpleNamespace(date=lambda: date(2026, 1, 2))
    history = HistoryRows(
        [(timestamp, {"Open": 10, "High": 12, "Low": 9, "Close": 11, "Volume": 5})]
    )

    class Ticker:
        def __init__(self, _symbol):
            pass

        def history(self, **kwargs):
            requested.update(kwargs)
            return history

    import backend.data.providers.yfinance_provider as provider_module

    monkeypatch.setattr(provider_module.yf, "Ticker", Ticker)
    candles = provider_module.YFinanceProvider(PriceBasis.UNADJUSTED).fetch_history(
        Instrument(symbol="TEST", provider_symbol="TEST"),
        interval=CandleInterval.DAILY,
        start=date(2026, 1, 1),
        end=date(2026, 1, 5),
    )

    assert requested["auto_adjust"] is False
    assert candles[0].price_basis == PriceBasis.UNADJUSTED
