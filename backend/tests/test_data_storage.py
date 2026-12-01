from datetime import UTC, date, datetime, timedelta, timezone

from backend.data.models import Candle, CandleInterval, Instrument
from backend.data.storage import SQLiteMarketDataStore


def test_store_upserts_candles_and_reads_them_in_order(tmp_path) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    instrument = Instrument(symbol="TEST", provider_symbol="TEST")
    store.save_instrument(instrument)
    first = Candle(
        symbol="TEST",
        interval=CandleInterval.DAILY,
        session_date=date(2026, 1, 2),
        open=10,
        high=12,
        low=9,
        close=11,
        volume=100,
        source="test-provider",
    )
    updated = first.model_copy(update={"close": 11.5})
    second = first.model_copy(update={"session_date": date(2026, 1, 5)})

    assert store.save_candles([second, first]) == 2
    assert store.save_candles([updated]) == 1

    candles = store.get_candles("TEST", CandleInterval.DAILY)
    assert [item.session_date for item in candles] == [
        date(2026, 1, 2),
        date(2026, 1, 5),
    ]
    assert candles[0].close == 11.5


def test_store_filters_date_range_and_lists_instruments(tmp_path) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    store.save_instrument(Instrument(symbol="TEST", provider_symbol="TEST"))
    for day in (1, 2, 5):
        store.save_candles(
            [
                Candle(
                    symbol="TEST",
                    interval=CandleInterval.DAILY,
                    session_date=date(2026, 1, day),
                    open=10,
                    high=12,
                    low=9,
                    close=11,
                    volume=100,
                    source="test-provider",
                )
            ]
        )

    result = store.get_candles(
        "TEST", CandleInterval.DAILY, start=date(2026, 1, 2), end=date(2026, 1, 4)
    )
    assert [candle.session_date for candle in result] == [date(2026, 1, 2)]
    assert store.list_instruments() == [
        Instrument(symbol="TEST", provider_symbol="TEST")
    ]


def test_store_round_trips_intraday_utc_timestamps(tmp_path) -> None:
    store = SQLiteMarketDataStore(tmp_path / "market.sqlite")
    store.save_instrument(Instrument(symbol="TEST", provider_symbol="TEST"))
    candle = Candle(
        symbol="TEST",
        interval=CandleInterval.MINUTE_5,
        timestamp_utc=datetime(2026, 1, 2, 8, 0, tzinfo=timezone(timedelta(hours=1))),
        open=10,
        high=12,
        low=9,
        close=11,
        volume=3,
        source="test-provider",
    )
    store.save_candles([candle])

    retrieved = store.get_candles("TEST", CandleInterval.MINUTE_5)

    assert len(retrieved) == 1
    assert retrieved[0].timestamp_utc == datetime(2026, 1, 2, 7, tzinfo=UTC)
    assert retrieved[0].session_date is None
