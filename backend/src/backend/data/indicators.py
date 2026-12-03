"""Transparent, close-only daily indicator calculations.

EMA uses an SMA seed and alpha=2/(period+1). RSI uses Wilder smoothing,
seeded by the mean of the first period gains/losses. MACD combines seeded
EMAs; its signal EMA is seeded by the first signal-period MACD values.
"""

from collections.abc import Sequence
from math import isfinite


def _numbers(values: Sequence[float]) -> list[float]:
    result = list(values)
    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not isfinite(value)
        for value in result
    ):
        raise ValueError("values must contain only finite numbers")
    return [float(value) for value in result]


def _prices(values: Sequence[float]) -> list[float]:
    result = _numbers(values)
    if any(value <= 0 for value in result):
        raise ValueError("prices must contain only finite positive numbers")
    return result


def _period(period: int) -> None:
    if isinstance(period, bool) or not isinstance(period, int) or period < 1:
        raise ValueError("period must be a positive integer")


def sma(values: Sequence[float], period: int) -> list[float | None]:
    _period(period)
    prices = _prices(values)
    result: list[float | None] = [None] * len(prices)
    running = 0.0
    for index, value in enumerate(prices):
        running += value
        if index >= period:
            running -= prices[index - period]
        if index >= period - 1:
            result[index] = running / period
    return result


def ema(values: Sequence[float], period: int) -> list[float | None]:
    return _ema(values, period, positive=True)


def _ema(values: Sequence[float], period: int, *, positive: bool) -> list[float | None]:
    _period(period)
    prices = _prices(values) if positive else _numbers(values)
    result: list[float | None] = [None] * len(prices)
    if len(prices) < period:
        return result
    current = sum(prices[:period]) / period
    result[period - 1] = current
    alpha = 2.0 / (period + 1)
    for index in range(period, len(prices)):
        current = alpha * prices[index] + (1.0 - alpha) * current
        result[index] = current
    return result


def rsi(values: Sequence[float], period: int = 14) -> list[float | None]:
    _period(period)
    prices = _prices(values)
    result: list[float | None] = [None] * len(prices)
    if len(prices) <= period:
        return result
    changes = [prices[i] - prices[i - 1] for i in range(1, len(prices))]
    average_gain = sum(max(change, 0.0) for change in changes[:period]) / period
    average_loss = sum(max(-change, 0.0) for change in changes[:period]) / period

    def value() -> float:
        if average_gain == 0 and average_loss == 0:
            return 50.0
        if average_loss == 0:
            return 100.0
        if average_gain == 0:
            return 0.0
        relative_strength = average_gain / average_loss
        return 100.0 - 100.0 / (1.0 + relative_strength)

    result[period] = value()
    for index in range(period + 1, len(prices)):
        change = changes[index - 1]
        average_gain = (average_gain * (period - 1) + max(change, 0.0)) / period
        average_loss = (average_loss * (period - 1) + max(-change, 0.0)) / period
        result[index] = value()
    return result


def macd(
    values: Sequence[float],
    fast_period: int = 12,
    slow_period: int = 26,
    signal_period: int = 9,
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    _period(fast_period)
    _period(slow_period)
    _period(signal_period)
    if fast_period >= slow_period:
        raise ValueError("fast_period must be less than slow_period")
    prices = _prices(values)
    fast = ema(prices, fast_period)
    slow = ema(prices, slow_period)
    line: list[float | None] = [
        (fast_value - slow_value)
        if fast_value is not None and slow_value is not None
        else None
        for fast_value, slow_value in zip(fast, slow, strict=True)
    ]
    first = slow_period - 1
    signal_values = _ema(
        [value for value in line[first:] if value is not None],
        signal_period,
        positive=False,
    )
    signal: list[float | None] = [None] * len(prices)
    for offset, value in enumerate(signal_values):
        signal[first + offset] = value
    histogram = [
        line_value - signal_value
        if line_value is not None and signal_value is not None
        else None
        for line_value, signal_value in zip(line, signal, strict=True)
    ]
    return line, signal, histogram
