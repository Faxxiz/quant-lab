import pytest

from backend.data.indicators import ema, macd, rsi, sma


def test_sma_known_values_and_warmup() -> None:
    assert sma([1, 2, 3, 4, 5], 3) == [None, None, 2.0, 3.0, 4.0]


def test_ema_sma_seed_and_recursive_values() -> None:
    # Period-3 seed is (1+2+3)/3=2; alpha=1/2 gives 3 then 4.
    assert ema([1, 2, 3, 4, 5], 3) == [None, None, 2.0, 3.0, 4.0]


def test_rsi_wilder_rising_falling_and_flat() -> None:
    assert rsi([1, 2, 3, 4], 2) == [None, None, 100.0, 100.0]
    assert rsi([4, 3, 2, 1], 2) == [None, None, 0.0, 0.0]
    assert rsi([5, 5, 5, 5], 2) == [None, None, 50.0, 50.0]


def test_rsi_wilder_recurrence_known_mixed_series() -> None:
    # Initial avg gain/loss are 1/0 => RSI 100. Next: 0.5/0.5 => 50.
    # Next: 0.25/0.75 => RSI 25.
    assert rsi([1, 2, 3, 2, 1], 2) == [None, None, 100.0, 50.0, 25.0]


def test_macd_line_signal_and_histogram_warmup() -> None:
    line, signal, histogram = macd([1, 2, 3, 4, 5], 2, 3, 2)
    assert line == [None, None, 0.5, 0.5, 0.5]
    assert signal == [None, None, None, 0.5, 0.5]
    assert histogram == [None, None, None, 0.0, 0.0]


def test_macd_non_flat_series_expected_values() -> None:
    line, signal, histogram = macd([10, 12, 11, 15, 14], 2, 3, 2)
    assert line == pytest.approx([None, None, 0.0, 2 / 3, 7 / 18], nan_ok=True)
    assert signal == pytest.approx([None, None, None, 1 / 3, 10 / 27], nan_ok=True)
    assert histogram == pytest.approx([None, None, None, 1 / 3, 1 / 54], nan_ok=True)


def test_insufficient_history_returns_null_warmup() -> None:
    assert sma([1, 2], 3) == [None, None]
    assert ema([1, 2], 3) == [None, None]
    assert rsi([1, 2], 3) == [None, None]
    line, signal, histogram = macd([1, 2], 1, 2, 2)
    assert line == [None, 0.5]
    assert signal == [None, None]
    assert histogram == [None, None]


@pytest.mark.parametrize("values", [[1, float("nan")], [1, float("inf")]])
def test_invalid_prices_are_rejected(values: list[float]) -> None:
    with pytest.raises(ValueError, match="finite numbers"):
        sma(values, 2)


def test_missing_price_is_rejected_without_filling() -> None:
    with pytest.raises(ValueError, match="finite numbers"):
        sma([1.0, None], 2)  # type: ignore[list-item]


def test_non_positive_closes_are_rejected() -> None:
    with pytest.raises(ValueError, match="finite positive"):
        ema([1.0, 0.0], 2)


def test_periods_and_macd_order_are_validated() -> None:
    with pytest.raises(ValueError):
        ema([1, 2], 0)
    with pytest.raises(ValueError, match="less than"):
        macd([1, 2, 3], 3, 3, 2)


def test_calculations_have_no_lookahead() -> None:
    prefix = [10, 12, 11, 14]
    extended = prefix + [1000]
    assert sma(prefix, 3) == sma(extended, 3)[: len(prefix)]
    assert ema(prefix, 3) == ema(extended, 3)[: len(prefix)]
    assert rsi(prefix, 2) == rsi(extended, 2)[: len(prefix)]
    assert macd(prefix, 2, 3, 2) == tuple(
        series[: len(prefix)] for series in macd(extended, 2, 3, 2)
    )
