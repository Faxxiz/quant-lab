import pytest

from backend.data.eligibility import (
    experiment_eligibility_reason,
    require_experiment_eligible,
)
from backend.data.models import AssetType, Instrument


def instrument(**overrides):
    values = {
        "symbol": "TEST",
        "provider_symbol": "TEST",
        "asset_type": AssetType.STOCK,
        "exchange": "NMS",
        "currency": "USD",
    }
    return Instrument(**(values | overrides))


@pytest.mark.parametrize("asset_type", [AssetType.STOCK, AssetType.ETF])
def test_us_stock_and_etf_metadata_are_eligible(asset_type):
    assert experiment_eligibility_reason(instrument(asset_type=asset_type)) is None
    require_experiment_eligible(instrument(asset_type=asset_type))


@pytest.mark.parametrize(
    "overrides",
    [
        {"asset_type": AssetType.CRYPTO},
        {"asset_type": AssetType.INDEX},
        {"exchange": None},
        {"exchange": "LSE"},
        {"exchange": "NASDAQ", "currency": "EUR"},
        {"currency": None},
    ],
)
def test_unsupported_or_ambiguous_metadata_is_rejected(overrides):
    result = instrument(**overrides)
    assert experiment_eligibility_reason(result)
    with pytest.raises(ValueError, match="not eligible"):
        require_experiment_eligible(result)
