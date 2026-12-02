from collections.abc import Iterable

from backend.data.models import Candle


def normalize_candles(candles: Iterable[Candle]) -> list[Candle]:
    """Reject duplicate candle keys and return candles in chronological order."""
    items = list(candles)
    keys = [
        (item.symbol, item.interval, item.price_basis, item.ordering_key)
        for item in items
    ]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate candle timestamps are not allowed")
    return sorted(
        items,
        key=lambda item: (
            item.symbol,
            item.interval.value,
            item.price_basis.value,
            item.ordering_key,
        ),
    )
